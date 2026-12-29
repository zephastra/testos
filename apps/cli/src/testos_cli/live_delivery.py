"""Observe a bounded delivery window on operator-owned loopback services."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

import typer
from pydantic import Field, model_validator

from . import brokers, check_pack, flow_observer, observer_plugins, trace_check
from .async_observation import Endpoint
from .capability_catalog import registry
from .delivery_check import SOURCES, Contract, Event, Expected, Observation, Retained, Window
from .local_retest import read, write
from .project_scan import fingerprint
from .state_check import ERRORS, Strict

Row = dict[str, Any]


class ObservationGap(ValueError):
    """Only timing and sample numbers can leave the collector on this failure."""

    def __init__(self, sample: int, gap_ms: int, limit_ms: int) -> None:
        super().__init__("Observation gap")
        self.sample = sample
        self.gap_ms = gap_ms
        self.limit_ms = limit_ms


class Projection(Strict):
    table: str
    op: str
    value: str

    def extract(self, image: flow_observer.Image) -> list[Expected]:
        result = []
        for row in image.values[self.table].values():
            values = [row[self.op], row[self.value]]
            if any(
                not isinstance(x, str) or not re.fullmatch("-?(0|[1-9][0-9]{0,15})", x)
                for x in values
            ):
                raise ValueError("Only synthetic integer projections")
            result.append(Expected(op=int(values[0]), value=int(values[1])))
        return result


class Sources(Strict):
    format: str = Field(pattern="^delivery-sources/1$")
    database: Projection
    worker: Projection
    message: Endpoint
    cache: Endpoint
    interval_ms: int = Field(ge=50, le=500)

    @model_validator(mode="after")
    def independent(self) -> Self:
        if (
            self.database.table == self.worker.table
            or self.message.mode != "queue"
            or self.cache.mode != "eventual"
            or (self.message.port, self.message.key) == (self.cache.port, self.cache.key)
        ):
            raise ValueError("Distinct observation sources required")
        return self


def scope(
    root: Path, profile: Path, index: int
) -> tuple[Sources, flow_observer.Observer, Contract, Row]:
    if profile.resolve(strict=True) != profile or profile.is_relative_to(root):
        raise ValueError("Use a private profile outside the project")
    cfg = Sources.model_validate(read(profile))
    db = flow_observer.configured(root)
    if set(db.tables) != {cfg.database.table, cfg.worker.table}:
        raise ValueError("Review both projections")
    for mapping in (cfg.database, cfg.worker):
        if mapping.op == mapping.value or not {mapping.op, mapping.value} <= set(
            db.tables[mapping.table]
        ):
            raise ValueError("Missing authorized columns")
    observer_plugins.require(root, "redis_observer")
    flow_observer.reader(db)
    pack = check_pack.manifest(root)
    if not 1 <= index <= len(pack.checks) or pack.checks[index - 1].method != "delivery_trace":
        raise ValueError("Select a delivery rule")
    check = pack.checks[index - 1]
    ref = Contract.model_validate(check.reference)
    if not 1000 <= ref.deadline_ms <= 10000 or len(ref.operations) > 8:
        raise ValueError("Live observation supports 1 to 8 operations and 1 to 10 seconds")
    retained = {mode: brokers.bind(root, mode) for mode in ref.retained}
    for mode, pin in retained.items():
        expected_limits = (
            dict(max_ready=len(ref.operations), max_unacked=0, min_consumers=0)
            if mode == "rabbitmq"
            else dict(min_end_offset=len(ref.operations))
        )
        if pin["limits"] != expected_limits:
            raise ValueError("Use dedicated retained audit queues with matching limits")
    code = check_pack.code_id(check, check_pack.inventory(root, pack))
    return (
        cfg,
        db,
        ref,
        dict(
            **(dict(retained=retained) if retained else {}),
            profile=fingerprint(cfg.model_dump()),
            reader=fingerprint(db.model_dump()),
            method=trace_check.method_pin(check_pack.capability(check)),
            asset=check_pack.revision(pack),
            index=index,
            revision=code,
        ),
    )


def redis_rows(queue: bytes | list[bytes], cache: bytes | list[bytes]) -> dict[str, list[Expected]]:
    if not isinstance(queue, list) or not isinstance(cache, bytes):
        raise ValueError("Unexpected Redis types")

    def pair(raw: Any) -> Expected:
        if not isinstance(raw, list) or len(raw) != 2:
            raise ValueError("Expected integer pair")
        return Expected(op=raw[0], value=raw[1])

    current = json.loads(cache) if cache else []
    if not isinstance(current, list):
        raise ValueError("Expected cache snapshot")
    return {
        "message": [pair(json.loads(msg)) for msg in queue],
        "cache": [pair(v) for v in current],
    }


def monitor(
    sample: Callable[[], dict[str, list[Expected]]],
    deadline: int,
    interval: int,
    ready: Callable[[], None],
) -> tuple[Observation, Row]:
    initial = sample()
    if set(initial) != set(SOURCES) or any(initial.values()):
        raise ValueError("Start with empty isolated sources")
    start = time.monotonic_ns()
    ready()
    first: dict[str, dict[tuple[int, int, int], int]] = {s: {} for s in SOURCES}
    n = 0
    previous = 0
    gap = 0
    while True:
        closing = (time.monotonic_ns() - start) >= deadline * 1_000_000
        snapshot = sample()
        elapsed = (time.monotonic_ns() - start + 999_999) // 1_000_000
        gap = max(gap, elapsed - previous)
        previous = elapsed
        n += 1
        if set(snapshot) != set(SOURCES):
            raise ValueError("Missing observation source")
        if gap > max(750, interval * 3):
            raise ObservationGap(n, gap, max(750, interval * 3))
        for name, rows in snapshot.items():
            if len(rows) > 512:
                raise ValueError("Too many events")
            current: dict[tuple[int, int, int], int] = {}
            for row in rows:
                seq = 0
                while (row.op, row.value, seq) in current:
                    seq += 1
                key = (row.op, row.value, seq)
                current[key] = first[name].get(key, elapsed)
            if name != "cache" and first[name].keys() - current.keys():
                raise ValueError("Append-only source changed")
            first[name] = current
        if closing:
            break
        if elapsed < deadline:
            time.sleep(min(interval, deadline - elapsed) / 1000)
    windows = {
        name: Window(
            closed=True,
            until_ms=elapsed,
            events=[
                Event(op=op, value=value, success=True, at_ms=at)
                for (op, value, _), at in rows.items()
            ],
        )
        for name, rows in first.items()
    }
    return Observation.model_validate(windows), dict(samples=n, elapsed_ms=elapsed, max_gap_ms=gap)


def retained_count(root: Path, mode: brokers.Mode, pin: Row) -> int:
    """Only count a dedicated, empty-at-start audit stream. Never consume."""
    sample = brokers.run(root, mode, pin)
    if sample["gate"] not in ("PASS", "BLOCK"):
        raise ValueError("Missing broker evidence")
    values = sample["observations"]
    if mode == "rabbitmq":
        if values["unacked"] or values["consumers"]:
            raise ValueError("Audit queue is not isolated")
        return int(values["ready"])
    if values["start"] != 0:
        raise ValueError("Partition was truncated")
    return int(values["end"])


def collect(
    root: Path, profile: Path, index: int, pin: str, ready: Callable[[], None]
) -> tuple[Row, Row]:
    from contextlib import ExitStack

    cfg, db, ref, binding = scope(root, profile, index)
    if fingerprint(binding) != pin:
        raise ValueError("Review the current sources first")
    connect = registry().resolve("redis_observer", "observer")
    with (
        flow_observer.exclusive(root),
        connect(root, cfg.message) as queue,
        connect(root, cfg.cache) as cache,
        ExitStack() as window,
    ):
        if (flow_observer.location(root) / "pending.json").exists():
            raise ValueError("Pending recovery")
        read_image = window.enter_context(flow_observer.capture_window(db))
        schema = None

        def sample() -> dict[str, list[Expected]]:
            nonlocal schema
            image = read_image()
            if schema is not None and schema != image.schema:
                raise ValueError("Projection changed")
            schema = image.schema
            return dict(
                database=cfg.database.extract(image),
                worker=cfg.worker.extract(image),
                **redis_rows(queue(), cache()),
            )

        pins = binding.get("retained", {})
        before = {mode: retained_count(root, mode, pins[mode]) for mode in ref.retained}
        if any(before.values()):
            raise ValueError("Nonempty audit broker")
        observation, stats = monitor(sample, ref.deadline_ms, cfg.interval_ms, ready)
        for mode in ref.retained:
            observation.retained[mode] = Retained(
                before=before[mode], after=retained_count(root, mode, pins[mode])
            )
        if ref.retained:
            stats["retained"] = observation.model_dump()["retained"]
        if ref.consumers:
            stats["consumers_required"] = ref.consumers
        if scope(root, profile, index)[3] != binding:
            raise ValueError("Source configuration changed")
    data = observation.model_dump(exclude_defaults=True)
    payload = dict(revision=binding["revision"], data=data) if binding["revision"] else data
    return payload, dict(
        **stats, scope=pin, schema=schema, sample=fingerprint(payload), execution="NOT_RUN"
    )


def join_consumers(payload: Row, stats: Row, exports: Row) -> tuple[Row, Row]:
    """Join bounded external consumer observations to this exact capture, without I/O."""
    from .delivery_check import Consumption

    raw = payload.get("data", payload)
    required = stats.get("consumers_required")
    if (
        not required
        or set(exports) != {"capture", "logs"}
        or exports["capture"] != fingerprint(stats)
        or stats["sample"] != fingerprint(payload)
        or "consumers" in raw
        or not isinstance(exports["logs"], dict)
        or set(exports["logs"]) != set(required)
        or not set(required) <= {"rabbitmq", "kafka"}
    ):
        raise ValueError("Unmatched consumer export")
    logs = {mode: Consumption.model_validate(v).model_dump() for mode, v in exports["logs"].items()}
    if not all(log["closed"] for log in logs.values()):
        raise ValueError("Consumer export incomplete")
    joined = Observation.model_validate(dict(raw, consumers=logs)).model_dump(exclude_defaults=True)
    result = dict(payload, data=joined) if "data" in payload else joined
    return result, dict(
        stats,
        original_sample=stats["sample"],
        capture=exports["capture"],
        consumer_export=fingerprint(exports),
        sample=fingerprint(result),
    )


def join_delivery(capture: Path, exports: Path, destination: Path, index: int = 1) -> None:
    """Attach already exported, synthetic consumer logs. No broker access or execution."""
    try:
        if (
            not 1 <= index <= 8
            or destination.exists()
            or destination.absolute() != destination.resolve()
        ):
            raise ValueError("New output directory required")
        stats = read(capture / "capture.json")
        data, metadata = join_consumers(read(check_pack.file(capture, index)), stats, read(exports))
        destination.mkdir(mode=0o700)
        write(destination / "capture.json", metadata)
        write(check_pack.file(destination, index), data)
        typer.echo(
            json.dumps(dict(status="JOINED", execution="NOT_RUN", sample=metadata["sample"]))
        )
    except ERRORS:
        typer.echo(json.dumps(dict(status="INCONCLUSIVE", execution="NOT_RUN")))
        raise typer.Exit(2) from None


def capture_delivery(
    profile: Path,
    destination: Path,
    connection: Path = typer.Option(..., "--connection"),
    index: int = 1,
    approve: str = "",
) -> None:
    """Preview a read-only delivery capture. Supply the reviewed digest to write a fresh sample."""
    from .connection import operator

    try:
        root = operator(connection).bound_project()
        profile = profile.absolute()
        destination = destination.absolute()
        if (
            destination.exists()
            or destination.resolve() != destination
            or not destination.parent.is_dir()
        ):
            raise ValueError("Use a new output directory")
        cfg, db, ref, binding = scope(root, profile, index)
        digest = fingerprint([binding, str(destination)])
        if not approve:
            typer.echo(
                json.dumps(
                    dict(
                        status="PREVIEW",
                        digest=digest,
                        execution="NOT_RUN",
                        project=str(root),
                        destination=str(destination),
                        database=db.database,
                        engine=db.engine,
                        reader=db.user,
                        port=db.port,
                        tables=db.tables,
                        sources=cfg.model_dump(
                            exclude={"message": {"password_file"}, "cache": {"password_file"}}
                        ),
                        retained=binding.get("retained", {}),
                        consumers_required=ref.consumers,
                        operations=len(ref.operations),
                        deadline_ms=ref.deadline_ms,
                        index=index,
                    )
                )
            )
            return
        if digest != approve:
            raise ValueError("Scope changed")
        destination.mkdir(mode=0o700)

        def ready() -> None:
            typer.echo('{"status":"READY"}', err=True)

        payload, stats = collect(root, profile, index, fingerprint(binding), ready)
        write(destination / "capture.json", stats)
        write(check_pack.file(destination, index), payload)
        typer.echo(
            json.dumps(
                dict(
                    status="AWAITING_CONSUMERS" if ref.consumers else "CAPTURED",
                    capture=fingerprint(stats),
                    **stats,
                )
            )
        )
    except ObservationGap as gap:
        typer.echo(
            json.dumps(
                dict(
                    status="INCONCLUSIVE",
                    execution="NOT_RUN",
                    reason="observation_gap",
                    sample=gap.sample,
                    gap_ms=gap.gap_ms,
                    limit_ms=gap.limit_ms,
                )
            )
        )
        raise typer.Exit(2) from None
    except (*ERRORS, ImportError, RuntimeError):
        typer.echo(
            json.dumps(
                dict(
                    status="INCONCLUSIVE",
                    execution="NOT_RUN",
                    reason="check_scope_empty_baseline_and_readers",
                )
            )
        )
        raise typer.Exit(2) from None
