"""Compare closed, local output trees, including keyed SQLite rows and overlapping calls."""

import json
import os
import re
import sqlite3
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from typing import Any, Literal, Self

import typer
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .data_job import digest
from .local_fixture import contents, regular
from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]
Tree = dict[str, str]
Fields = dict[str, list[str]]
Keys = dict[tuple[object, ...], str]
ERRORS = (OSError, ValueError, KeyError, TypeError, RecursionError, sqlite3.Error, OverflowError)
LIMIT = 16 * 1024 * 1024


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Plan(Strict):
    format: Literal["state-check/1", "state-check/2", "state-check/3"]
    reference: str
    candidate: str
    repeated: str | None = None
    database: str | None = None
    keys: Fields = Field(default_factory=dict, max_length=32)
    workers: int | None = Field(default=None, ge=2, le=8)

    @model_validator(mode="after")
    def validate_plan(self) -> Self:
        names = [self.reference, self.candidate]
        if self.format == "state-check/3":
            if not self.database or not self.database.endswith(".testos-db.json"):
                raise ValueError("Provide a reviewed logical database projection")
        elif (self.repeated is not None) != (self.format == "state-check/2"):
            raise ValueError("Use state-check/2 for a distinct snapshot after replay")
        if self.repeated is not None:
            names.append(self.repeated)
        if self.database is not None:
            names.append(self.database)
        if (
            len({s.casefold() for s in names}) != len(names)
            or any(not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}(?<!\.)", s) for s in names)
            or bool(self.keys) != (self.database is not None)
            or any(not v or len(set(v)) != len(v) for v in self.keys.values())
        ):
            raise ValueError("Specify separate local trees and unambiguous database keys")
        return self


def snapshot(root: Path) -> Tree:
    root = root.absolute()
    tree: Tree = {}
    size = 0

    def scan(path: Path, depth: int) -> None:
        nonlocal size
        if depth > 12 or path.resolve(strict=True) != path or not path.is_dir():
            raise ValueError("Invalid snapshot root")
        for entry in path.iterdir():
            name = entry.relative_to(root).as_posix()
            if (
                len(tree) >= 512
                or len(name) > 256
                or entry.is_symlink()
                or os.path.isjunction(entry)
                or entry.resolve(strict=True) != entry
            ):
                raise ValueError("Linked or oversized snapshot")
            if entry.is_dir():
                tree[name + "/"] = "directory"
                scan(entry, depth + 1)
            else:
                regular(entry)
                with entry.open("rb") as stream:
                    body = stream.read(LIMIT - size + 1)
                size += len(body)
                if size > LIMIT:
                    raise ValueError("Snapshot too large")
                tree[name] = digest(body)

    scan(root, 0)
    return tree


class Interval(Strict):
    worker: int
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    completed: bool


class Batch(Strict):
    runs: list[Interval] = Field(min_length=2, max_length=8)
    snapshot: str


def record_batch(
    candidate: Path, workers: int, operation: Callable[[int], None], trace: Path
) -> None:
    """For a trusted local harness only. The agent cannot select or supply executable code."""
    if type(workers) is not int or not 2 <= workers <= 8 or trace.exists():
        raise ValueError("Use a fresh trace for two to eight approved operations")
    intervals = measure_batch(workers, operation)
    batch = Batch(runs=intervals, snapshot=fingerprint(snapshot(candidate)))
    write(trace, batch.model_dump())


def measure_batch(workers: int, operation: Callable[[int], None]) -> list[Interval]:
    if type(workers) is not int or not 2 <= workers <= 8:
        raise ValueError("Invalid worker count")
    start = Barrier(workers, timeout=10)

    def run(index: int) -> Interval:
        start.wait()
        # Windows Python 3.12 monotonic() can round an entire transaction to one tick.
        begin = time.perf_counter_ns()
        done = False
        try:
            operation(index)
            done = True
        except Exception:
            pass  # Never put an application's exception text in an evidence packet.
        return Interval(worker=index, start=begin, end=time.perf_counter_ns(), completed=done)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run, range(workers)))


def overlap(batch: Batch, count: int, subject: str) -> Row:
    events = batch.runs
    if (
        sorted(e.worker for e in events) != list(range(count))
        or any(e.end <= e.start for e in events)
        or batch.snapshot != subject
    ):
        raise ValueError("Unrelated or incomplete concurrency evidence")
    return dict(
        workers=count,
        overlap_ns=max(0, min(e.end for e in events) - max(e.start for e in events)),
        completed=sum(e.completed for e in events),
    )


def typed(value: Any) -> tuple[str, Any]:
    if isinstance(value, bytes):
        return "blob", digest(value)
    if isinstance(value, float):
        return "real", value.hex()
    return type(value).__name__, value


def database(path: Path, sha: str, keys: Fields) -> tuple[str, int, dict[str, Keys]]:
    payload = contents(path)
    if digest(payload) != sha:
        raise ValueError("Database changed")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(payload)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LIMIT)
        deadline = time.monotonic() + 3
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        if db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
            raise ValueError("Unreadable database")
        kinds = {
            name: kind
            for schema, name, kind, *_ in db.execute("PRAGMA table_list")
            if schema == "main" and not name.lower().startswith("sqlite_") and kind != "view"
        }
        if kinds != dict.fromkeys(keys, "table"):
            raise ValueError("Declare every ordinary table")
        schema_sha = fingerprint(
            list(db.execute("SELECT type,name,sql FROM sqlite_schema ORDER BY type,name"))
        )
        violations = sum(1 for _ in db.execute("PRAGMA foreign_key_check"))
        tables: dict[str, Keys] = {}
        total = 0
        for table, fields in keys.items():
            quoted = table.replace('"', '""')
            cursor = db.execute(f'SELECT * FROM "{quoted}"')
            names = [item[0] for item in cursor.description]
            indexes = [names.index(field) for field in fields]
            rows: Keys = {}
            for row in cursor:
                total += 1
                key = tuple(typed(row[i]) for i in indexes)
                if total > 50000 or any(row[i] is None for i in indexes) or key in rows:
                    raise ValueError("Missing or duplicate key, or too many rows")
                rows[key] = fingerprint([typed(v) for v in row])
            tables[table] = rows
        return schema_sha, violations, tables


def differences(before: Keys, after: Keys) -> Row:
    shared = before.keys() & after.keys()
    changed = sum(before[k] != after[k] for k in shared)
    return dict(
        unchanged=len(shared) - changed,
        equal_count_mismatch=len(before) == len(after)
        and (changed > 0 or len(shared) != len(before)),
        expected=len(before),
        observed=len(after),
        added=len(after.keys() - before.keys()),
        removed=len(before.keys() - after.keys()),
        changed=changed,
    )


def file_details(
    root: Path, plan: Plan, changed: list[str], before: Tree, after: Tree
) -> list[Row]:
    """Explain the first differing byte without retaining any content."""
    out = []
    for name in changed[:64]:
        pair = []
        for directory, tree in ((plan.reference, before), (plan.candidate, after)):
            path = root / directory / name
            regular(path)
            with path.open("rb") as stream:
                raw = stream.read(LIMIT + 1)
            if len(raw) > LIMIT or digest(raw) != tree[name]:
                raise ValueError("File changed while reading")
            pair.append(raw)
        left, right = pair
        offset = next(
            (i for i, (x, y) in enumerate(zip(left, right, strict=False)) if x != y),
            min(len(left), len(right)),
        )
        out.append(
            dict(
                path=name,
                expected_bytes=len(left),
                observed_bytes=len(right),
                first_difference=offset,
                change="truncated"
                if offset == len(right)
                else "appended"
                if offset == len(left)
                else "modified",
            )
        )
    return out


def inspect_trees(root: Path, plan: Plan, before: Tree, after: Tree) -> Row:
    facts: Row = {}
    if plan.database:
        name = plan.database
        from .relational_snapshot import projection

        capture = projection if plan.format == "state-check/3" else database
        schema, invalid, expected = capture(
            root / plan.reference / name, before.pop(name), plan.keys
        )
        if invalid:
            raise ValueError("Reference violates a foreign key")
        observed, violations, actual = capture(
            root / plan.candidate / name, after.pop(name), plan.keys
        )
        facts["database"] = dict(
            same_schema=schema == observed,
            foreign_key_violations=violations,
            tables={k: differences(rows, actual[k]) for k, rows in expected.items()},
        )
    facts["files"] = dict(
        added=sorted(after.keys() - before.keys()),
        removed=sorted(before.keys() - after.keys()),
        changed=sorted(k for k in after.keys() & before.keys() if before[k] != after[k]),
        expected=len(before),
        observed=len(after),
    )

    # A move is only a hint: keep both original changes in the verdict.
    def by_content(tree: Tree, paths: list[str]) -> dict[str, list[str]]:
        groups: dict[str, list[str]] = {}
        for path in paths:
            if not path.endswith("/"):
                groups.setdefault(tree[path], []).append(path)
        return groups

    removed = by_content(before, facts["files"]["removed"])
    added = by_content(after, facts["files"]["added"])
    hints = [
        dict(previous=removed[key][0], current=added[key][0])
        for key in sorted(removed.keys() & added.keys())
        if len(removed[key]) == len(added[key]) == 1
    ]
    if hints:
        facts["possible_moves"] = hints
    changed = facts["files"]["changed"]
    if changed:
        facts["file_details"] = file_details(root, plan, changed, before, after)
        facts["omitted_file_details"] = max(0, len(changed) - 64)
    return facts


def evaluate(facts: Row, plan: Plan) -> str:
    if "error" in facts:
        return "INCONCLUSIVE"
    if plan.workers:
        batch = facts["batch"]
        if batch["workers"] != plan.workers or not batch["overlap_ns"]:
            return "INCONCLUSIVE"
        if batch["completed"] != plan.workers:
            return "INCONCLUSIVE"
    first = compare_state(facts, plan)
    if not plan.repeated:
        return first
    if "replay" not in facts:
        return "INCONCLUSIVE"
    second = compare_state(facts["replay"], plan)
    if "INCONCLUSIVE" in (first, second):
        return "INCONCLUSIVE"
    return "BLOCK" if "BLOCK" in (first, second) else "PASS"


def compare_state(facts: Row, plan: Plan) -> str:
    checks = [facts["files"]]
    if plan.database:
        db = facts["database"]
        if set(db["tables"]) != set(plan.keys):
            return "INCONCLUSIVE"
        if plan.format == "state-check/3" and (
            not db["same_schema"] or db["foreign_key_violations"] is not None
        ):
            return "INCONCLUSIVE"
        if not db["same_schema"] or db["foreign_key_violations"]:
            return "BLOCK"
        checks.extend(db["tables"].values())
    if any(c[k] for c in checks for k in ("added", "removed", "changed")):
        return "BLOCK"
    return "PASS"


def verified(folder: Path, pin: str) -> Row:
    record = read(folder / "approval.json")
    report = read(folder / "receipt.json")
    plan = Plan.model_validate(record["criteria"]["plan"])
    if (
        fingerprint(report) != pin
        or report["approval"] != fingerprint(record)
        or report["gate"] != evaluate(report["facts"], plan)
        or report["release"] != "UNDECIDED"
        or record["format"] != plan.format
    ):
        raise ValueError("Unverified result")
    return record


def perform(
    plan: Path,
    folder: Path,
    approve: str | None = None,
    previous: Path | None = None,
    previous_sha: str | None = None,
) -> Row:
    plan, folder = plan.absolute(), folder.absolute()
    root = plan.parent
    cfg = Plan.model_validate(read(plan))
    ref, actual = root / cfg.reference, root / cfg.candidate
    replay = root / cfg.repeated if cfg.repeated else None
    if replay and (
        folder.is_relative_to(replay) or replay.samefile(actual) or replay.samefile(ref)
    ):
        raise ValueError("Keep replay separate from the earlier snapshots and evidence")
    if (
        folder.resolve() != folder
        or folder.is_relative_to(ref)
        or folder.is_relative_to(actual)
        or ref.samefile(actual)
    ):
        raise ValueError("Keep results separate from the two snapshots")
    before, after = snapshot(ref), snapshot(actual)
    if not before:
        raise ValueError("Empty reference snapshot")
    repeat = snapshot(replay) if replay else None
    criteria = dict(
        plan=cfg.model_dump(exclude=set() if replay else {"repeated"}),
        reference=fingerprint(before),
        root=fingerprint(str(root)),
    )
    trace = read(root / "batch.json") if cfg.workers else None
    binding: Row = dict(
        format=cfg.format,
        criteria=criteria,
        subject=fingerprint(after),
        batch=fingerprint(trace) if trace else None,
        parent=previous_sha,
    )
    if repeat is not None:
        binding["repeated"] = fingerprint(repeat)
    if previous is not None or previous_sha is not None:
        if (
            not previous
            or not previous_sha
            or verified(previous.absolute(), previous_sha)["criteria"] != criteria
        ):
            raise ValueError("Original criteria required")
    pin = fingerprint(binding)
    if approve is None:
        return dict(status="PREVIEW", digest=pin, **binding)
    if pin != approve:
        raise ValueError("Changed snapshot")
    folder.mkdir(mode=0o700)
    write(folder / "approval.json", binding)
    try:
        facts = inspect_trees(root, cfg, before.copy(), after.copy())
        if repeat is not None:
            # Compare the same approved baseline independently with both final states.
            second = cfg.model_copy(update={"candidate": cfg.repeated})
            facts["replay"] = inspect_trees(root, second, before, repeat)
        if cfg.workers:
            target = binding["repeated"] if replay else binding["subject"]
            facts["batch"] = overlap(Batch.model_validate(trace), cfg.workers, target)
        if (
            fingerprint(snapshot(ref)) != criteria["reference"]
            or fingerprint(snapshot(actual)) != binding["subject"]
            or (replay is not None and fingerprint(snapshot(replay)) != binding["repeated"])
            or (trace is not None and fingerprint(read(root / "batch.json")) != binding["batch"])
        ):
            raise ValueError("Inputs changed")
    except ERRORS as exc:
        facts = dict(error=type(exc).__name__)
    report = dict(approval=pin, gate=evaluate(facts, cfg), release="UNDECIDED", facts=facts)
    write(folder / "receipt.json", report)
    return dict(digest=fingerprint(report), **report)


def state_check(
    plan: Path,
    folder: Path,
    approve: str | None = None,
    previous: Path | None = None,
    previous_sha: str | None = None,
) -> None:
    """Compare two private output trees. Optional database and concurrency checks."""
    try:
        report = perform(plan, folder, approve, previous, previous_sha)
    except ERRORS as exc:
        raise typer.BadParameter("Check the snapshots, batch, prior receipt and approval") from exc
    typer.echo(json.dumps(report))
    if approve is not None:
        raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(report["gate"], 2))


def state_result(folder: Path, pin: str) -> None:
    """Recheck the local result without opening the candidate or reference again."""
    try:
        verified(folder.absolute(), pin)
        report = read(folder.absolute() / "receipt.json")
        if fingerprint(report) != pin:
            raise ValueError("Changed receipt")
    except ERRORS as exc:
        raise typer.BadParameter("Check the state receipt and digest") from exc
    typer.echo(json.dumps(dict(integrity="VERIFIED", **report)))
