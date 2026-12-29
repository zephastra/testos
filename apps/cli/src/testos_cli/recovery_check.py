"""Replay a declared write strategy on throwaway SQLite copies across lost connections."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, BrokenBarrierError
from typing import Literal

from pydantic import Field, model_validator
from testos_driver_sdk.check_pack import Data

from .transfer_check import Account, Contract, Entry, Observed, Row, Transfer, compare, consistent

Cut = Literal["after_debit", "before_commit", "after_commit"]


class Injection(Data):
    transaction: int = Field(ge=1, le=12)
    point: Cut


class Scenario(Contract):
    cuts: list[Injection] = Field(min_length=1, max_length=8)
    retry_workers: int = Field(default=1, ge=1, le=4)

    @model_validator(mode="after")
    def bounded(self) -> Scenario:
        if len(self.transfers) > 12 or any(x.transaction > len(self.transfers) for x in self.cuts):
            raise ValueError("Choose an existing transaction in a bounded scenario")
        if len(set((x.transaction, x.point) for x in self.cuts)) != len(self.cuts):
            raise ValueError("Duplicate fault")
        return self


class Strategy(Data):
    atomic: bool
    deduplicate: bool
    retry: bool


def apply(
    path: Path, op: Transfer, strategy: Strategy, cut: Cut | None, ready: Barrier | None = None
) -> None:
    # No SQL, paths or executables come from the candidate. Closing an uncommitted
    # connection models losing the caller before a commit. No explicit rollback.
    with closing(sqlite3.connect(path, timeout=1, isolation_level=None)) as conn:
        if ready is not None:
            ready.wait()
        conn.execute("BEGIN IMMEDIATE")
        if (
            strategy.deduplicate
            and conn.execute("SELECT 1 FROM done WHERE id=?", (op.op,)).fetchone()
        ):
            return
        for number, (key, amount) in enumerate(((op.debit, -op.amount), (op.credit, op.amount))):
            conn.execute("UPDATE accounts SET balance=balance+? WHERE id=?", (amount, key))
            conn.execute("INSERT INTO events VALUES (?,?,?)", (op.op, key, amount))
            if number == 0:
                if not strategy.atomic:
                    conn.execute("COMMIT")
                    conn.execute("BEGIN IMMEDIATE")
                if cut == "after_debit":
                    return
        conn.execute("INSERT INTO done VALUES (?)", (op.op,))
        if cut == "before_commit":
            return
        conn.execute("COMMIT")
        # after_commit is a committed write with a lost acknowledgment.


def readback(path: Path, before: list[Account]) -> Observed:
    with closing(sqlite3.connect(path, timeout=1)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Unverified copy")
        return Observed(
            closed=True,
            before=before,
            after=[Account(key=k, balance=b) for k, b in conn.execute("SELECT * FROM accounts")],
            entries=[
                Entry(op=o, key=k, change=d) for o, k, d in conn.execute("SELECT * FROM events")
            ],
        )


def replay(path: Path, op: Transfer, strategy: Strategy, workers: int) -> Row:
    from . import state_check
    from .project_scan import fingerprint

    # All connections must be open before any replay acquires the write lock.
    ready = Barrier(workers, timeout=3)
    subject = fingerprint([op.model_dump(), strategy.model_dump(), workers])
    runs = state_check.measure_batch(workers, lambda _: apply(path, op, strategy, None, ready))
    batch = state_check.Batch(runs=runs, snapshot=subject)
    return state_check.overlap(batch, workers, subject)


def trial(path: Path, ref: Scenario, strategy: Strategy, cut: Injection) -> Row:
    with closing(sqlite3.connect(path, timeout=1)) as conn:
        conn.executescript(
            "CREATE TABLE accounts(id INTEGER PRIMARY KEY,balance INTEGER);"
            "CREATE TABLE events(op INTEGER,id INTEGER,delta INTEGER);"
            "CREATE TABLE done(id INTEGER);"
        )
        conn.executemany(
            "INSERT INTO accounts VALUES (?,?)", [(a.key, a.balance) for a in ref.opening]
        )
        conn.commit()
    initial = readback(path, ref.opening)
    before = initial.after
    checkpoint = False
    batch: Row = {}
    for index, op in enumerate(ref.transfers, 1):
        if cut.transaction != index:
            apply(path, op, strategy, None)
            continue
        apply(path, op, strategy, cut.point)
        boundary = index if cut.point == "after_commit" else index - 1
        # Empty prefix is valid at the first precommit failure.
        prefix = ref.model_copy(update={"transfers": ref.transfers[:boundary]})
        checkpoint = consistent(compare(prefix, readback(path, before)))
        if strategy.retry and ref.retry_workers > 1:
            batch = replay(path, op, strategy, ref.retry_workers)
        elif strategy.retry:
            apply(path, op, strategy, None)
    result = compare(ref, readback(path, before))
    return dict(
        point=cut.point,
        transaction=cut.transaction,
        checkpoint=checkpoint,
        retried=strategy.retry,
        **(dict(replay=batch) if batch else {}),
        final=result,
    )


def observe(reference: Row, candidate: Row, limit: int) -> Row:
    ref = Scenario.model_validate(reference)
    strategy = Strategy.model_validate(candidate)
    if ref.retry_workers > 1 and not strategy.retry:
        return dict(complete=False, cleaned=True, reason="retry_disabled")
    if limit:
        raise ValueError("Use exact checks")
    try:
        with TemporaryDirectory(prefix="testos-sqlite-") as directory:
            root = Path(directory)
            rows = [
                trial(root / f"copy-{i}.db", ref, strategy, cut) for i, cut in enumerate(ref.cuts)
            ]
        return dict(
            complete=not root.exists(), cleaned=not root.exists(), cases=len(rows), trials=rows
        )
    except (sqlite3.Error, OSError, BrokenBarrierError):
        return dict(complete=False, cleaned=False)


def verdict(facts: Row, rules: Row | None = None) -> str:
    if facts.get("complete") is not True:
        return "INCONCLUSIVE"
    rows = facts["trials"]
    workers = (rules or {}).get("retry_workers")
    if (
        rules
        and workers
        and [dict(transaction=r.get("transaction"), point=r.get("point")) for r in rows]
        != rules["cuts"]
    ):
        return "INCONCLUSIVE"
    if workers or any("replay" in r for r in rows):
        for row in rows:
            batch = row.get("replay")
            if (
                not isinstance(batch, dict)
                or row.get("retried") is not True
                or any(
                    type(batch.get(k)) is not int for k in ("workers", "completed", "overlap_ns")
                )
                or not 2 <= batch["workers"] <= 4
                or batch["completed"] != batch["workers"]
                or batch["overlap_ns"] <= 0
                or (workers and batch["workers"] != workers)
            ):
                return "INCONCLUSIVE"
    if (
        not facts["cleaned"]
        or not 1 <= len(rows) <= 8
        or facts["cases"] != len(rows)
        or any(not row["final"]["complete"] for row in rows)
    ):
        return "INCONCLUSIVE"
    return (
        "PASS" if all(row["checkpoint"] and consistent(row["final"]) for row in rows) else "BLOCK"
    )
