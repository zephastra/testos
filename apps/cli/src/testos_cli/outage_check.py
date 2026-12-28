"""Bounded fault rehearsal against a private in-process worker and disposable SQLite."""

from __future__ import annotations

import socket
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from time import monotonic_ns, perf_counter_ns, sleep
from typing import Any, Literal

from pydantic import Field, model_validator
from testos_driver_sdk.check_pack import Data

Row = dict[str, Any]
Fault = Literal["offline", "lost_ack", "slow_ack", "parallel_retry", "tcp_drop", "tcp_delay"]


class Scenario(Data):
    faults: list[Fault] = Field(min_length=1, max_length=4)
    timeout_ms: int = Field(ge=1, le=100)
    delay_ms: int = Field(ge=2, le=500)

    @model_validator(mode="after")
    def bounded(self) -> Scenario:
        if len(set(self.faults)) != len(self.faults) or self.delay_ms <= self.timeout_ms:
            raise ValueError("Choose distinct faults and a delay exceeding the timeout")
        return self


class Strategy(Data):
    retry: bool
    deduplicate: bool


def serve(path: Path, job: int, deduplicate: bool) -> None:
    with closing(sqlite3.connect(path, timeout=1)) as db:
        db.execute("BEGIN IMMEDIATE")
        if (
            not deduplicate
            or not db.execute("SELECT 1 FROM effects WHERE job=?", (job,)).fetchone()
        ):
            db.execute("INSERT INTO effects VALUES (?)", (job,))
        db.commit()


def readback(path: Path) -> list[int]:
    with closing(sqlite3.connect(path, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Cannot verify restored worker")
        return [row[0] for row in db.execute("SELECT job FROM effects ORDER BY rowid")]


def exchange(
    path: Path, candidate: Strategy, job: int, scenario: Scenario, fault: Fault | None = None
) -> tuple[str, int]:
    """One private TCP connection per attempt. No configurable host, routes or payloads."""
    with socket.create_server(("127.0.0.1", 0), backlog=1) as listener:
        listener.settimeout(2)
        with socket.create_connection(listener.getsockname(), timeout=2) as client:
            peer, address = listener.accept()
            with peer:
                if address != client.getsockname():
                    raise ValueError("Unexpected connection")
                peer.settimeout(2)
                client.sendall(bytes([job]))
                if peer.recv(1) != bytes([job]):
                    raise ValueError("Missing request")
                serve(path, job, candidate.deduplicate)
                start = perf_counter_ns()
                if fault == "tcp_drop":
                    peer.shutdown(socket.SHUT_WR)
                    if client.recv(1) != b"":
                        raise ValueError("Unexpected reply")
                    return "closed", 0
                if fault == "tcp_delay":
                    client.settimeout(scenario.timeout_ms / 1000)
                    try:
                        client.recv(1)
                    except TimeoutError:
                        pass
                    else:
                        raise ValueError("Timeout not observed")
                    # Recheck the full delay on a high resolution clock before releasing the ACK.
                    deadline = start + scenario.delay_ms * 1_000_000
                    while (remaining := deadline - perf_counter_ns()) > 0:
                        sleep(remaining / 1e9)
                    client.settimeout(2)
                peer.sendall(b"K")
                if client.recv(1) != b"K":
                    raise ValueError("Failed ACK")
                return ("late" if fault else "ok"), (perf_counter_ns() - start) // 1_000_000


def network_trial(path: Path, scenario: Scenario, candidate: Strategy, fault: Fault) -> Row:
    outcome, elapsed = exchange(path, candidate, 1, scenario, fault)
    initial = readback(path)
    if candidate.retry:
        exchange(path, candidate, 1, scenario)
    exchange(path, candidate, 2, scenario)
    final = readback(path)
    return dict(
        fault=fault,
        transport="loopback_tcp",
        reply=outcome,
        timed_out=outcome == "late",
        waited_ms=elapsed,
        late_ack=outcome == "late",
        injected=initial == [1]
        and (
            (fault == "tcp_drop" and outcome == "closed")
            or (fault == "tcp_delay" and outcome == "late" and elapsed >= scenario.delay_ms)
        ),
        retried=candidate.retry,
        effects=final.count(1),
        probe=final.count(2),
        unexpected=len(set(final) - {1, 2}),
    )


def trial(path: Path, scenario: Scenario, candidate: Strategy, fault: Fault) -> Row:
    with closing(sqlite3.connect(path, timeout=1)) as db:
        db.execute("CREATE TABLE effects(job INTEGER NOT NULL)")
    if fault in ("tcp_drop", "tcp_delay"):
        return network_trial(path, scenario, candidate, fault)
    ready, ack, start = Event(), Event(), Event()

    def worker() -> None:
        if fault != "offline":
            serve(path, 1, candidate.deduplicate)
        ready.set()
        if fault == "slow_ack":
            if not start.wait(2):
                raise ValueError("Missing client")
            sleep(scenario.delay_ms / 1000)
            ack.set()

    with ThreadPoolExecutor(max_workers=1) as service:
        first = service.submit(worker)
        if not ready.wait(2):
            raise ValueError("Missing worker checkpoint")
        begin = monotonic_ns()
        start.set()
        timed_out = not ack.wait(scenario.timeout_ms / 1000)
        waited = (monotonic_ns() - begin) // 1_000_000
        first.result(timeout=2)
    initial = readback(path)
    # A new worker reopens durable state. Always send a distinct probe after restart.
    width = 4 if fault == "parallel_retry" else 1
    barrier = Barrier(width, timeout=3)

    def replay() -> None:
        barrier.wait()
        serve(path, 1, candidate.deduplicate)

    with ThreadPoolExecutor(max_workers=width) as restarted:
        if timed_out and candidate.retry:
            pending = [restarted.submit(replay) for _ in range(width)]
            for future in pending:
                future.result(timeout=4)
        restarted.submit(serve, path, 2, candidate.deduplicate).result(timeout=2)
    final = readback(path)
    return dict(
        fault=fault,
        timed_out=timed_out,
        waited_ms=waited,
        late_ack=ack.is_set(),
        injected=initial == ([] if fault == "offline" else [1])
        and ack.is_set() == (fault == "slow_ack")
        and timed_out,
        retried=timed_out and candidate.retry,
        **(
            dict(replays=width if timed_out and candidate.retry else 0)
            if fault == "parallel_retry"
            else {}
        ),
        effects=final.count(1),
        probe=final.count(2),
        unexpected=len(set(final) - {1, 2}),
    )


def observe(reference: Row, candidate: Row, limit: int) -> Row:
    scenario = Scenario.model_validate(reference)
    policy = Strategy.model_validate(candidate)
    if limit:
        raise ValueError("Use exact checks")
    try:
        with TemporaryDirectory(prefix="testos-worker-") as directory:
            root = Path(directory)
            rows = [
                trial(root / f"{i}.db", scenario, policy, fault)
                for i, fault in enumerate(scenario.faults)
            ]
        return dict(
            complete=not root.exists() and all(row["injected"] for row in rows),
            cleaned=not root.exists(),
            cases=len(rows),
            trials=rows,
        )
    except (sqlite3.Error, OSError, ValueError, RuntimeError):
        return dict(complete=False, cleaned=False)


def verdict(facts: Row) -> str:
    rows = facts.get("trials", [])
    if (
        facts.get("cleaned") is not True
        or not 1 <= len(rows) <= 4
        or facts.get("cases") != len(rows)
        or any(
            r.get("injected") is not True
            or (r.get("fault") != "tcp_drop" and r.get("timed_out") is not True)
            or (
                r.get("fault") in ("tcp_drop", "tcp_delay")
                and (
                    r.get("transport") != "loopback_tcp"
                    or r.get("retried") is not True
                    or r.get("reply") != ("closed" if r["fault"] == "tcp_drop" else "late")
                )
            )
            or (r.get("fault") == "parallel_retry" and r.get("replays") != 4)
            or any(
                type(r.get(k)) is not int or r[k] < 0 for k in ("effects", "probe", "unexpected")
            )
            for r in rows
        )
    ):
        return "INCONCLUSIVE"
    return (
        "PASS"
        if all(r["effects"] == r["probe"] == 1 and r["unexpected"] == 0 for r in rows)
        else "BLOCK"
    )
