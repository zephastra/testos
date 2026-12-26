"""Bounded JSON requests against a disposable loopback service with independent state checks."""

from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, ClassVar, Literal, Self
from uuid import uuid4

import httpx
from pydantic import Field, model_validator

from . import local_api, state_check
from .data_job import digest
from .local_fixture import Fixture, contents
from .project_scan import fingerprint
from .state_check import Strict

Row = dict[str, Any]
Scalar = str | int | bool | None
Key = local_api.Key


class Effect(Strict):
    table: Key
    change: Literal["insert", "update", "delete"]
    row: dict[Key, Scalar] = Field(min_length=1, max_length=32)


def public(values: dict[str, Scalar]) -> None:
    for k, v in values.items():
        if re.search("token|secret|password|cookie|authorization|credential|api_?key", k, re.I):
            raise ValueError("Use public fields only")
        if isinstance(v, str) and not re.fullmatch(r"[\w .-]{0,64}", v):
            raise ValueError("Only short synthetic markers")
        if type(v) is int and abs(v) > 10**12:
            raise ValueError("Integer out of scope")


class Step(Strict):
    multiple: ClassVar[bool] = False
    method: Literal["POST", "PATCH", "PUT", "DELETE", "GET"]
    check: local_api.Get
    body: dict[Key, Scalar] = Field(default_factory=dict, max_length=24)
    effects: list[Effect] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        public(self.body)
        if self.method in ("GET", "DELETE") and self.body:
            raise ValueError("Unexpected body")
        if self.method == "GET" and self.effects:
            raise ValueError("A read must leave data unchanged")
        if self.method != "GET" and not self.effects and self.check.status < 400:
            raise ValueError("A successful write needs an independent expected effect")
        if self.check.status >= 400 and self.effects:
            raise ValueError("A rejected request must have no effects")
        if not self.multiple and len({x.table for x in self.effects}) != len(self.effects):
            raise ValueError("Only one changed row per table per request")
        for effect in self.effects:
            public(effect.row)
        return self


class Flow(Strict):
    origin: str
    fixture: str = Field(pattern=r"^[0-9a-f]{32}$")
    steps: list[Step] = Field(min_length=2, max_length=8)
    watch: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    contract: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        local_api.ApiPlan(origin=self.origin, steps=[s.check for s in self.steps])
        if not any(s.effects for s in self.steps):
            raise ValueError("Use the existing read-only API method")
        return self


def schema(fixture: Fixture) -> dict[str, list[str]]:
    """Only ordinary tables with declared unambiguous primary keys qualify."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(contents(fixture.seed))
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        tables = [
            name
            for _, name, kind, *_ in db.execute("PRAGMA table_list")
            if kind == "table" and not name.lower().startswith("sqlite_")
        ]
        if not 1 <= len(tables) <= 32:
            raise ValueError("Use a small disposable schema")
        keys = {}
        for name in sorted(tables):
            cols = db.execute(
                "SELECT name FROM pragma_table_info(?) WHERE pk>0 ORDER BY pk", (name,)
            ).fetchall()
            if not cols:
                raise ValueError("Missing primary key")
            keys[name] = [x[0] for x in cols]
        return keys


def column_types(fixture: Fixture, keys: dict[str, list[str]]) -> dict[str, dict[str, str]]:
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(contents(fixture.seed))
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        return {
            table: dict(db.execute("SELECT name,type FROM pragma_table_info(?)", (table,)))
            for table in keys
        }


def capture(f: Fixture, keys: dict[str, list[str]]) -> tuple[str, dict[str, state_check.Keys]]:
    f.check()
    sha, violations, rows = state_check.database(f.work, digest(contents(f.work)), keys)
    if violations:
        raise ValueError("Foreign key violation")
    return sha, rows


def files(root: Path, flow: Flow) -> dict[str, str]:
    return state_check.snapshot(root / flow.watch) if flow.watch else {}


def bind(root: Path, flow: Flow) -> Row:
    if flow.contract is not None:
        from .flow_draft import contract

        if contract(root)[0] != flow.contract:
            raise ValueError("API contract changed")
    fixture = Fixture(root, flow.fixture)
    if fixture.pending.exists() or not fixture.matches():
        raise ValueError("Recovery required")
    keys = schema(fixture)
    types = column_types(fixture, keys)
    for step in flow.steps:
        for effect in step.effects:
            if not set(effect.row) <= types[effect.table].keys():
                raise ValueError("Expected column not found")
            if not set(keys[effect.table]).issubset(effect.row):
                raise ValueError("Specify the expected primary key")
    before = capture(fixture, keys)
    return dict(
        fixture=fixture.binding,
        keys=keys,
        schema=before[0],
        files=fingerprint(files(root, flow)),
        warning="Only this disposable database may change. Watched files are never restored.",
        working=str(fixture.work),
    )


def row_values(payload: bytes, columns: list[str], effect: Effect) -> Row | None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(payload)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        deadline = time.monotonic() + 3
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        table = effect.table
        available = {x[0] for x in db.execute("SELECT name FROM pragma_table_info(?)", (table,))}
        if not set(effect.row) <= available:
            raise ValueError("Missing expected column")
        where = " AND ".join('"' + k.replace('"', '""') + '"=?' for k in columns)
        cur = db.execute(
            f'SELECT * FROM "{table}" WHERE {where} LIMIT 2', [effect.row[k] for k in columns]
        )
        rows = cur.fetchall()
        if len(rows) != 1:
            return None
        return dict(zip([c[0] for c in cur.description], rows[0], strict=True))


def row_matches(payload: bytes, columns: list[str], effect: Effect) -> bool:
    values = row_values(payload, columns, effect)
    return values is not None and all(
        state_check.typed(values[k]) == state_check.typed(v) for k, v in effect.row.items()
    )


def compare(
    step: Step,
    keys: dict[str, list[str]],
    before: dict[str, state_check.Keys],
    after: dict[str, state_check.Keys],
    old: bytes,
    new: bytes,
) -> tuple[bool, list[Row]]:
    expected = {x.table: x for x in step.effects}
    ok = True
    results = []
    for index, table in enumerate(keys, 1):
        left, right = before[table], after[table]
        counts = state_check.differences(left, right)
        effect = expected.get(table)
        passed = left == right
        if effect:
            key = tuple(state_check.typed(effect.row[k]) for k in keys[table])
            direction = {"insert": (False, True), "update": (True, True), "delete": (True, False)}
            passed = (
                (key in left, key in right) == direction[effect.change]
                and left.get(key) != right.get(key)
                and counts["added"] + counts["removed"] + counts["changed"] == 1
                and row_matches(old if effect.change == "delete" else new, keys[table], effect)
            )
        if effect or left != right:
            results.append(dict(table=index, matched=passed, **counts))
        ok &= passed
    return ok, results


def request(client: httpx.Client, origin: str, path: str, step: Step, row: Row) -> Row:
    start = time.monotonic()
    client.cookies.clear()
    with client.stream(
        step.method,
        origin + path,
        json=step.body if step.method in {"POST", "PUT", "PATCH"} else None,
    ) as response:
        row["http_status"] = response.status_code
        if response.status_code != step.check.status:
            row.update(status="BLOCK", reason="http_status")
            return {}
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise ValueError("Unsupported encoding")
        payload = bytearray()
        for chunk in response.iter_raw():
            if len(payload) + len(chunk) > 524288 or time.monotonic() - start > 5:
                raise ValueError("Response budget exceeded")
            payload.extend(chunk)
        return local_api.decode(bytes(payload))


def run(root: Path, flow: Flow, pin: Row) -> Row:
    fixture = Fixture(root, flow.fixture)
    steps: list[Row] = [dict(step=i, status="NOT_RUN") for i in range(1, len(flow.steps) + 1)]
    gate = "INCONCLUSIVE"
    recovery = "REQUIRED"
    previous: Row = {}
    watch_clean = True
    uncertain = False
    keys = pin["keys"]
    with fixture.exclusive():
        if bind(root, flow) != pin:
            raise ValueError("Approved fixture or file state changed")
        fixture.begin(uuid4().hex)
        try:
            old = contents(fixture.work)
            _, before = capture(fixture, keys)
            original = files(root, flow)
            if fingerprint(original) != pin["files"]:
                raise ValueError("File baseline changed")
            with httpx.Client(
                trust_env=False,
                follow_redirects=False,
                timeout=3,
                headers={"Accept-Encoding": "identity", "Accept": "application/json"},
            ) as client:
                for step, row in zip(flow.steps, steps, strict=True):
                    path = local_api.path_for(step.check, previous)
                    if path is None:
                        row["reason"] = "unapproved_or_missing_id"
                        break
                    uncertain = True
                    row["status"] = "INCONCLUSIVE"
                    response = request(client, flow.origin, path, step, row)
                    uncertain = False
                    sha, after = capture(fixture, keys)
                    new = contents(fixture.work)
                    valid, tables = compare(step, keys, before, after, old, new)
                    tree = files(root, flow)
                    row.update(
                        tables=tables,
                        files=dict(
                            added=len(tree.keys() - original.keys()),
                            removed=len(original.keys() - tree.keys()),
                            changed=sum(
                                original[k] != tree[k] for k in original.keys() & tree.keys()
                            ),
                        ),
                    )
                    watch_clean = tree == original
                    if row["status"] == "BLOCK":
                        gate = "BLOCK"
                        break
                    errors = local_api.mismatches(step.check, response, previous)
                    if errors or not valid or sha != pin["schema"] or not watch_clean:
                        gate = "BLOCK"
                        row.update(
                            status=gate,
                            reason="response"
                            if errors
                            else "files"
                            if not watch_clean
                            else "database",
                        )
                        break
                    row["status"] = "PASS"
                    previous = response
                    old, before = new, after
                else:
                    gate = "PASS"
        except (*state_check.ERRORS, httpx.HTTPError):
            gate = "INCONCLUSIVE"
        finally:
            try:
                if not uncertain:
                    recovery = fixture.restore()
                if not watch_clean or fingerprint(files(root, flow)) != pin["files"]:
                    recovery = "REQUIRED"
            except state_check.ERRORS:
                recovery = "REQUIRED"
            if recovery == "REQUIRED" and gate == "PASS":
                gate = "INCONCLUSIVE"
    return dict(gate=gate, recovery=recovery, steps=steps)
