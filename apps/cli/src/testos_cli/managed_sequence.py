"""Version 3 sequences use the existing local approval, transport and evidence paths."""

from __future__ import annotations

import os
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Literal, Self
from uuid import uuid4

import httpx
from pydantic import Field, model_validator

from . import api_flow, local_api, state_check
from . import flow_observer as remote
from .local_fixture import Fixture, contents
from .local_retest import write
from .project_scan import fingerprint
from .state_check import Fields, Keys, Strict

Row = dict[str, Any]


class Action(api_flow.Step):
    multiple: ClassVar[bool] = True
    workers: int = Field(default=1, ge=1, le=4)
    conflicts: int = Field(default=0, ge=0, le=3)
    source: int | None = Field(default=None, ge=1, le=7)


class Sequence(Strict):
    origin: str
    fixture: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    observer: Literal["postgresql", "mysql"] | None = None
    steps: list[Action] = Field(min_length=2, max_length=8)
    watch: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    contract: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def bounds(self) -> Self:
        local_api.ApiPlan(origin=self.origin, steps=[s.check for s in self.steps])
        if bool(self.fixture) == bool(self.observer) or not any(s.effects for s in self.steps):
            raise ValueError("Choose one database and at least one verified effect")
        if sum(s.workers for s in self.steps) > 12:
            raise ValueError("Limit of twelve requests")
        for i, s in enumerate(self.steps, 1):
            if s.workers > 1 and (s.method == "GET" or s.check.status >= 300):
                raise ValueError("Repeat approved writes only")
            if s.conflicts >= s.workers:
                raise ValueError("At least one request must succeed")
            if s.source and (s.source >= i or not (s.check.previous_id or s.check.same)):
                raise ValueError("Use a previous response for a declared dependency")
        return self


@dataclass
class State:
    schema: str
    rows: dict[str, Keys]
    raw: bytes | remote.Image

    def values(self, effect: api_flow.Effect, columns: list[str], key: tuple[object, ...]) -> Row:
        if isinstance(self.raw, bytes):
            values = api_flow.row_values(self.raw, columns, effect)
            if values is None:
                raise ValueError("Key no longer resolves")
            return values
        return self.raw.values[effect.table][key]


def matches(
    old: State, new: State, e: api_flow.Effect, columns: list[str], key: tuple[object, ...]
) -> bool:
    image = old if e.change == "delete" else new
    observed = image.values(e, columns, key)
    if any(state_check.typed(observed[k]) != state_check.typed(v) for k, v in e.row.items()):
        return False
    if e.change == "update":
        previous = old.values(e, columns, key)
        return all(
            state_check.typed(previous[k]) == state_check.typed(observed[k])
            for k in observed.keys() - e.row.keys()
        )
    return True


def identity(e: api_flow.Effect, fields: Fields, server: bool) -> tuple[object, ...]:
    return tuple(e.row[k] if server else state_check.typed(e.row[k]) for k in fields[e.table])


def validate(flow: Sequence, keys: Fields, types: Row) -> None:
    for step in flow.steps:
        seen = set()
        for e in step.effects:
            if (
                e.table not in keys
                or not set(e.row) <= types[e.table].keys()
                or not set(keys[e.table]) <= e.row.keys()
            ):
                raise ValueError("Include the complete key and only observed columns")
            if e.change == "update" and not e.row.keys() - set(keys[e.table]):
                raise ValueError("Include expected changed columns")
            if any(e.row[k] is None for k in keys[e.table]):
                raise ValueError("Null key")
            if flow.observer and any(v is not None and type(v) is not str for v in e.row.values()):
                raise ValueError("Use exact database text or null")
            item = (e.table, identity(e, keys, bool(flow.observer)))
            if item in seen:
                raise ValueError("Specify the net effect once per key")
            seen.add(item)


def configuration(root: Path, flow: Sequence) -> remote.Observer:
    cfg = remote.configured(root, flow.origin)
    if cfg.engine != flow.observer:
        raise ValueError("Observer mismatch")
    return cfg


def files(root: Path, flow: Sequence) -> dict[str, str]:
    return state_check.snapshot(root / flow.watch) if flow.watch else {}


def bind(root: Path, flow: Sequence) -> Row:
    if flow.contract:
        from .flow_draft import contract

        if contract(root)[0] != flow.contract:
            raise ValueError("API contract changed")
    if flow.fixture:
        fixture = Fixture(root, flow.fixture)
        if fixture.pending.exists() or not fixture.matches():
            raise ValueError("Restore fixture first")
        keys = api_flow.schema(fixture)
        validate(flow, keys, api_flow.column_types(fixture, keys))
        sha, _ = api_flow.capture(fixture, keys)
        pin: Row = dict(fixture=fixture.binding, working=str(fixture.work), keys=keys, schema=sha)
    else:
        cfg = configuration(root, flow)
        if os.path.lexists(remote.location(root) / "pending.json"):
            raise ValueError("Confirm recovery first")
        image = remote.capture(cfg)
        validate(flow, image.keys, image.types)
        pin = dict(
            observer=remote.baseline(root, cfg, image),
            watch=flow.watch,
            schema=image.schema,
            keys=image.keys,
            columns=cfg.tables,
            version=image.version,
            working=f"{cfg.engine} 127.0.0.1:{cfg.port}/{cfg.database}",
            warning="Read-only projection. Restore all external state before retrying.",
        )
    pin.update(files=fingerprint(files(root, flow)), requests=sum(s.workers for s in flow.steps))
    return pin


def compare(step: Action, keys: Fields, old: State, new: State) -> tuple[bool, list[Row]]:
    # Check exact changed key sets as well as independently supplied field values.
    results = []
    ok = True
    for i, table in enumerate(keys, 1):
        left, right = old.rows[table], new.rows[table]
        expected = {
            identity(e, keys, isinstance(old.raw, remote.Image)): e
            for e in step.effects
            if e.table == table
        }
        changed = {k for k in left.keys() | right.keys() if left.get(k) != right.get(k)}
        if not expected and not changed:
            continue
        passed = changed == expected.keys()
        if passed:
            for key, e in expected.items():
                direction = (
                    "insert" if key not in left else "delete" if key not in right else "update"
                )
                if direction != e.change or not matches(old, new, e, keys[table], key):
                    passed = False
        ok &= passed
        results.append(dict(table=i, matched=passed, **state_check.differences(left, right)))
    return ok, results


def attempt(flow: Sequence, step: Action, path: str, prior: Row, row: Row) -> tuple[Row, bool]:
    results: list[Row] = [{} for _ in range(step.workers)]
    calls: list[Row] = [{} for _ in results]
    row["calls"] = calls
    with ExitStack() as stack:
        clients = [
            stack.enter_context(
                httpx.Client(
                    trust_env=False,
                    follow_redirects=False,
                    timeout=3,
                    headers={"Accept-Encoding": "identity", "Accept": "application/json"},
                )
            )
            for _ in results
        ]

        def invoke(i: int) -> None:
            results[i] = api_flow.request(clients[i], flow.origin, path, step, calls[i])

        if step.workers == 1:
            invoke(0)
        else:
            events = state_check.measure_batch(step.workers, invoke)
            subject = fingerprint(calls)
            row["intervals"] = [event.model_dump() for event in events]
            row["batch"] = state_check.overlap(
                state_check.Batch(runs=events, snapshot=subject), step.workers, subject
            )
            if row["batch"]["completed"] != step.workers:
                row["reason"] = "request_uncertain"
                return {}, True
    accepted = []
    conflicts = 0
    for call, response in zip(calls, results, strict=True):
        if call["http_status"] == 409 and step.conflicts:
            conflicts += 1
            call.pop("reason", None)
            call["status"] = "CONFLICT"
        elif call["http_status"] != step.check.status:
            row["reason"] = "http_status"
        elif local_api.mismatches(step.check, response, prior):
            call["status"] = "BLOCK"
            row["reason"] = "response"
        else:
            call["status"] = "PASS"
            accepted.append(response)
    if conflicts != step.conflicts:
        row["reason"] = "conflict_count"
    if row.get("reason"):
        row["status"] = "BLOCK"
        return {}, False
    # Data dependencies may consume only values shared by every successful worker.
    common = {
        k: v
        for k, v in accepted[0].items()
        if type(v) in (int, str, bool)
        and all(type(r.get(k)) is type(v) and r[k] == v for r in accepted[1:])
    }
    return common, False


def run(root: Path, flow: Sequence, pin: Row) -> Row:
    fx = Fixture(root, flow.fixture) if flow.fixture else None
    cfg = None if fx else configuration(root, flow)
    keys = pin["keys"]

    def capture() -> State:
        if fx:
            sha, rows = api_flow.capture(fx, keys)
            return State(sha, rows, contents(fx.work))
        if cfg is None:
            raise ValueError("Missing observer")
        image = remote.capture(cfg)
        return State(image.schema, image.rows, image)

    run_id = uuid4().hex
    rows: list[Row] = [dict(step=i, status="NOT_RUN") for i in range(1, len(flow.steps) + 1)]
    responses: list[Row] = []
    gate = "INCONCLUSIVE"
    recovery = "REQUIRED"
    uncertain = False
    lease = fx.exclusive() if fx else remote.exclusive(root)
    with lease:
        if bind(root, flow) != pin:
            raise ValueError("Changed scope")
        old = capture()
        tree = files(root, flow)
        if fingerprint(tree) != pin["files"] or old.schema != pin["schema"]:
            raise ValueError("Baseline moved")
        marker: Row = {}
        if fx:
            fx.begin(run_id)
        else:
            if (
                not isinstance(old.raw, remote.Image)
                or not cfg
                or remote.baseline(root, cfg, old.raw) != pin["observer"]
            ):
                raise ValueError("Data changed")
            marker = remote.evidence(pin, run_id)
            write(remote.location(root) / "pending.json", marker)
        try:
            for step, row in zip(flow.steps, rows, strict=True):
                prior = (
                    responses[step.source - 1]
                    if step.source
                    else responses[-1]
                    if responses
                    else {}
                )
                path = local_api.path_for(step.check, prior)
                if path is None:
                    row["reason"] = "unapproved_or_missing_id"
                    break
                row["status"] = "INCONCLUSIVE"
                uncertain = True
                response, uncertain = attempt(flow, step, path, prior, row)
                if uncertain:
                    break
                new = capture()
                if new.schema != pin["schema"]:
                    gate = "BLOCK"
                    row.update(status=gate, reason="schema")
                    break
                valid, tables = compare(step, keys, old, new)
                actual = files(root, flow)
                row.update(
                    tables=tables,
                    files=dict(
                        added=len(actual.keys() - tree.keys()),
                        removed=len(tree.keys() - actual.keys()),
                        changed=sum(tree[k] != actual[k] for k in tree.keys() & actual.keys()),
                    ),
                )
                if not valid or tree != actual or row["status"] == "BLOCK":
                    gate = "BLOCK"
                    row.update(
                        status=gate, reason=row.get("reason", "database" if not valid else "files")
                    )
                    break
                if step.workers > 1 and row["batch"]["overlap_ns"] <= 0:
                    row.update(reason="no_overlap")
                    break
                row["status"] = "PASS"
                responses.append(response)
                old = new
            else:
                gate = "PASS"
        except (*state_check.ERRORS, httpx.HTTPError, RuntimeError):
            gate = "INCONCLUSIVE"
            row.setdefault(
                "reason", "request_uncertain" if uncertain else "observation_unavailable"
            )
        finally:
            try:
                if not uncertain:
                    if fx:
                        recovery = fx.restore()
                        if tree != files(root, flow):
                            recovery = "REQUIRED"
                    elif cfg and tree == files(root, flow):
                        if remote.baseline(root, cfg, remote.capture(cfg)) == pin["observer"]:
                            remote.clear(root, marker, False)
                            recovery = "UNCHANGED"
            except state_check.ERRORS:
                recovery = "REQUIRED"
            if recovery == "REQUIRED" and gate == "PASS":
                gate = "INCONCLUSIVE"
    return dict(gate=gate, steps=rows, recovery=recovery, run=run_id)
