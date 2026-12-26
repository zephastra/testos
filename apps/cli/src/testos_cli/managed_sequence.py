"""Version 3 sequences use the existing local approval, transport and evidence paths."""

from __future__ import annotations

import os
import time
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Literal, Self
from uuid import uuid4

import httpx
from pydantic import Field, model_validator

from . import api_flow, correlation, local_api, monitors, state_check
from . import flow_observer as remote
from .capability_catalog import registry
from .consistency_method import identity
from .data_job import digest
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
    from .observer_plugins import require

    cfg = remote.configured(root, flow.origin)
    require(root, cfg.engine + "_live_projection")
    if cfg.engine != flow.observer:
        raise ValueError("Observer mismatch")
    return cfg


def files(root: Path, flow: Sequence) -> dict[str, str]:
    return state_check.snapshot(root / flow.watch) if flow.watch else {}


def bind(root: Path, flow: Sequence, linked: Row | None = None) -> Row:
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
    if linked:
        rule = linked["rule"]
        effect = flow.steps[linked["step"] - 1].effects[rule["effect"] - 1]
        if pin["keys"][effect.table] != [rule["column"]]:
            raise ValueError("Use a single-column primary key for receipt identity")
        pin["guard"] = dict(profiles=linked["profiles"], files=pin["files"], watch=flow.watch)
    return pin


def run(
    root: Path,
    flow: Sequence,
    pin: Row,
    *,
    linked: Row | None = None,
    checkpoints: dict[int, tuple[monitors.Mode, Row]] | None = None,
) -> Row:
    attempt = registry().resolve("concurrent_api_sequence", "method")
    compare = registry().resolve("row_consistency", "method")
    fx = Fixture(root, flow.fixture) if flow.fixture else None
    cfg = None if fx else configuration(root, flow)
    keys = pin["keys"]

    def capture() -> State:
        if fx:
            fx.check()
            payload = contents(fx.work)
            sha, violations, rows = state_check.database(fx.work, digest(payload), keys)
            if violations:
                raise ValueError("Foreign key violation")
            return State(sha, rows, payload)
        if cfg is None:
            raise ValueError("Missing observer")
        image = remote.capture(cfg)
        return State(image.schema, image.rows, image)

    run_id = uuid4().hex
    rows: list[Row] = [dict(step=i, status="NOT_RUN") for i in range(1, len(flow.steps) + 1)]
    snapshots: Row = {}

    def snapshot(state: State) -> str:
        return fingerprint([state.schema, {k: sorted(v.values()) for k, v in state.rows.items()}])

    responses: list[Row] = []
    gate = "INCONCLUSIVE"
    recovery = "REQUIRED"
    uncertain = False
    awaiting_close = False
    # Prepare trust material once. Clients, cookies and connections stay per request.
    context = httpx.create_ssl_context(trust_env=False)
    lease = fx.exclusive() if fx else remote.exclusive(root)
    with lease, remote.exclusive(root) if linked and fx else nullcontext():
        if bind(root, flow, linked) != pin:
            raise ValueError("Changed scope")
        old = capture()
        tree = files(root, flow)
        if fingerprint(tree) != pin["files"] or old.schema != pin["schema"]:
            raise ValueError("Baseline moved")
        marker: Row = {}
        if linked:
            row = rows[0]
            try:
                if not correlation.baseline(root, linked["profiles"]):
                    raise ValueError("Stale batch")
            except (*state_check.ERRORS, ImportError, RuntimeError):
                row.update(status="INCONCLUSIVE", reason="baseline_unavailable")
                return dict(gate="INCONCLUSIVE", steps=rows, recovery="UNCHANGED", run=run_id)
        snapshots["before"] = snapshot(old)
        if fx:
            if linked:
                write(fx.folder / (run_id + ".guard.json"), pin["guard"])
            fx.begin("linked:" + run_id + ":" + fingerprint(pin["guard"]) if linked else run_id)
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
                row["action"] = fingerprint([run_id, row["step"]])
                active = linked if linked and row["step"] == linked["step"] else None
                if (
                    active
                    and row["step"] > 1
                    and not correlation.baseline(root, active["profiles"])
                ):
                    row["reason"] = "stale_batch"
                    break
                started = time.monotonic_ns()
                uncertain = True
                awaiting_close = bool(active)
                response, uncertain = attempt(flow, step, path, prior, row, context=context)
                row["http_ms"] = (time.monotonic_ns() - started) // 1000000
                if uncertain:
                    break
                new = capture()
                snapshots["last"] = snapshot(new)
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
                if active:
                    rule = active["rule"]
                    effect = step.effects[rule["effect"] - 1]
                    actual_row = new.values(
                        effect, keys[effect.table], identity(effect, keys, bool(cfg))
                    )
                    if not correlation.matches(
                        response[rule["response"]], actual_row[rule["column"]], server=bool(cfg)
                    ):
                        gate = "BLOCK"
                        row.update(status=gate, reason="correlation_mismatch")
                        break
                    facts: Row = dict(response_row_matched=True)
                    row["correlation"] = facts
                    verdict, reason = correlation.observe(
                        root, active["profiles"], started, facts, active.get("stable_ms", 0)
                    )
                    awaiting_close = not facts.get("closed")
                    if verdict != "PASS":
                        gate = verdict
                        row.update(status=gate, reason=reason)
                        break
                    if snapshot(capture()) != snapshot(new) or files(root, flow) != tree:
                        gate = "BLOCK"
                        row.update(status=gate, reason="state_drift")
                        break
                if checkpoints and row["step"] in checkpoints:
                    mode, monitor_pin = checkpoints[row["step"]]
                    row["reason"] = "observation_unavailable"
                    finding = monitors.run(root, mode, monitor_pin)
                    row["observer"] = dict(mode=mode, **finding)
                    if finding["gate"] != "PASS" or not finding.get("observations"):
                        gate = "BLOCK" if finding["gate"] == "BLOCK" else "INCONCLUSIVE"
                        row.update(status=gate, reason=mode + "_" + finding["reason"])
                        break
                    row.pop("reason")
                row["status"] = "PASS"
                responses.append(response)
                old = new
            else:
                gate = "PASS"
        except (*state_check.ERRORS, httpx.HTTPError, RuntimeError, ImportError):
            gate = "INCONCLUSIVE"
            row.setdefault(
                "reason", "request_uncertain" if uncertain else "observation_unavailable"
            )
        finally:
            try:
                # An open batch may still be writing. Never race a producer with a restore.
                if not uncertain and not awaiting_close:
                    if fx:
                        result = fx.restore(keep_pending=True)
                        snapshots["restored"] = snapshot(capture())
                        if (
                            snapshots["before"] == snapshots["restored"]
                            and tree == files(root, flow)
                            and (not linked or correlation.baseline(root, linked["profiles"]))
                        ):
                            fx.pending.unlink()
                            recovery = result
                        elif not linked:
                            fx.pending.unlink()
                    elif cfg and tree == files(root, flow):
                        final = remote.capture(cfg)
                        snapshots["restored"] = final.digest()
                        if remote.baseline(root, cfg, final) == pin["observer"] and (
                            not linked or correlation.baseline(root, linked["profiles"])
                        ):
                            remote.clear(root, marker, False)
                            recovery = "UNCHANGED"
            except (*state_check.ERRORS, ImportError, RuntimeError):
                recovery = "REQUIRED"
            if recovery == "REQUIRED" and gate == "PASS":
                gate = "INCONCLUSIVE"
    return dict(gate=gate, steps=rows, recovery=recovery, run=run_id, snapshots=snapshots)
