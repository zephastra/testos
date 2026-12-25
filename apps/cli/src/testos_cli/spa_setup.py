"""Compile a reviewed local edit from matching browser, JSON and relational samples."""

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import typer
from testos_contracts.spa import CookieLogin, Selection, SpaEdit, SpaIntake, SpaSetup

from .local_api import decode
from .local_retest import read
from .project_scan import fingerprint as sha
from .spa_journal import Stream
from .spa_storage import Row, capture, snapshot, valid


def candidates(obj: Row, path: tuple[str, ...] = ()) -> Iterator[tuple[list[str], Row]]:
    yield list(path), obj
    if len(path) < 3:
        for name, value in obj.items():
            if isinstance(value, dict) and valid(name):
                yield from candidates(value, (*path, name))


def locate(setup: SpaSetup, api: Row, schema: Row, rows: Row) -> tuple[Row, Row]:
    binding, values, _ = match_record(setup, api, schema, rows)
    return binding, values


def match_record(
    setup: SpaSetup | SpaIntake, api: Row, schema: Row, rows: Row
) -> tuple[Row, Row, int]:
    """Match one public sample. A pinned execution must also match its approved ID."""
    names = (
        list(setup.before) if isinstance(setup, SpaIntake) else [*setup.changes, *setup.unchanged]
    )
    matches = []
    for path, obj in candidates(api):
        values = {k: obj.get(k) for k in names}
        if not all(type(v) is str and 0 < len(v) <= 96 for v in values.values()):
            continue
        if isinstance(setup, SpaIntake) and values != setup.before:
            continue
        if len(set(values.values())) != len(names):
            continue
        for table, spec in schema.items():
            key = spec["primary"]
            if type(obj.get(key)) is not int or (
                isinstance(setup, SpaSetup) and obj[key] != setup.sample
            ):
                continue
            for row in rows[table]:
                if row[key] != obj[key]:
                    continue
                mapping = {}
                for name, value in values.items():
                    fields = [k for k, v in row.items() if v == value]
                    if len(fields) != 1:
                        break
                    mapping[name] = fields[0]
                else:
                    refs = {col: row[col] for col, _, _ in spec["references"]}
                    if all(type(obj.get(k)) is int and obj[k] == v for k, v in refs.items()):
                        matches.append(
                            (
                                dict(
                                    path=path,
                                    table=table,
                                    columns=mapping,
                                    schema=schema,
                                    references=refs,
                                ),
                                values,
                                obj[key],
                            )
                        )
    if len(matches) != 1:
        raise ValueError("Need one unambiguous matching API object and database row")
    return matches[0]


def project(setup: SpaSetup, binding: Row, schema: Row, rows: Row) -> tuple[Row, Row]:
    return project_sample(setup.sample, binding, schema, rows)


def project_sample(sample: int, binding: Row, schema: Row, rows: Row) -> tuple[Row, Row]:
    if schema != binding["schema"]:
        raise ValueError("Changed storage schema")
    table = binding["table"]
    key = schema[table]["primary"]
    (target,) = [item for item in rows[table] if item[key] == sample]
    fields = binding["columns"]
    values = {name: target[column] for name, column in fields.items()}
    # Preserve every other cell, including the FK, siblings, parent rows and extra columns.
    stable = {k: v for k, v in rows.items() if k != table}
    stable[table] = [
        {k: v for k, v in item.items() if k not in fields.values()} if item is target else item
        for item in rows[table]
    ]
    return values, stable


def unpack(setup: SpaSetup, binding: Row, obj: Row) -> Row:
    for key in binding["path"]:
        obj = obj[key]
    primary = binding["schema"][binding["table"]]["primary"]
    for key, expected in {primary: setup.sample, **binding["references"]}.items():
        if type(obj.get(key)) is not int or obj[key] != expected:
            raise ValueError("Changed record identity or relation")
    return {name: obj[name] for name in binding["columns"]}


def login_cookie(
    ctx: Any, origin: str, spec: CookieLogin, identity: str, password: str, refresh: str | None
) -> None:
    body = {spec.identity: identity, spec.password_key: password}
    if spec.option:
        key, value = spec.option
        body[key] = value
    res = ctx.request.post(origin + spec.path, data=body, max_redirects=0, timeout=8000)
    try:
        if res.status != 200 or not ctx.cookies(origin + (refresh or "/")):
            raise ValueError("No confirmed fixture session")
    finally:
        res.dispose()


def fetch_json(
    origin: str,
    route: str,
    reads: list[str],
    identity: str,
    password: str,
    bearer: str,
    basic: bool,
) -> Row:
    if route not in reads:
        raise ValueError("Outside reviewed JSON reads")
    auth = (identity, password) if basic else None
    headers = {} if basic else {"Authorization": "Bearer " + bearer}
    with httpx.Client(base_url=origin, trust_env=False, auth=auth, timeout=6) as client:
        with client.stream("GET", route, headers=headers) as res:
            if (
                res.status_code != 200
                or res.headers.get("content-type", "").split(";")[0] != "application/json"
            ):
                raise ValueError("No approved JSON response")
            raw = bytearray()
            for block in res.iter_bytes():
                if len(raw) + len(block) > 65536:
                    raise ValueError("Review sample size")
                raw.extend(block)
    return decode(bytes(raw))


class LearnedSite:
    """The environment owns the copy, recovery, transient secrets and any extra oracles."""

    def __init__(
        self,
        lab: Any,
        setup: SpaSetup,
        identity: str,
        password: str,
        bearer: str,
        *,
        projection: dict[str, list[str]] | None = None,
        checks: Callable[[], Row] | None = None,
        basic: bool = False,
        streams: dict[str, Stream] | None = None,
    ):
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{4,5}", lab.origin):
            raise ValueError("Use an isolated local fixture")
        self.lab = lab
        self.setup = setup
        self.seed, self.origin = lab.seed, lab.origin
        self._identity, self._password, self._bearer = identity, password, bearer
        self.projection = projection
        if checks is not None and streams is not None:
            raise ValueError("Ambiguous journal source")
        self.streams = streams
        self.checks = checks
        self.basic = basic
        self.learned: Row = {}

    def login(self, ctx: Any) -> None:
        login_cookie(
            ctx, self.origin, self.setup.login, self._identity, self._password, self.setup.refresh
        )

    def fetch(self) -> Row:
        return self.read_json(self.setup.endpoint)

    def read_json(self, route: str) -> Row:
        return fetch_json(
            self.origin,
            route,
            self.setup.reads,
            self._identity,
            self._password,
            self._bearer,
            self.basic,
        )

    def learn(self, extra: dict[str, tuple[str, str]]) -> SpaEdit:
        schema, rows = snapshot(self.lab.sql, self.setup, self.projection)
        binding, before = locate(self.setup, self.fetch(), schema, rows)
        values, stable = project(self.setup, binding, schema, rows)
        if before != values or "preserved" in extra:
            raise ValueError("Unconfirmed fixture")
        self.learned = binding
        self.binding = sha([self.lab.binding, self.setup.model_dump(mode="json"), binding])
        pin = sha(stable)
        return SpaEdit(
            **self.setup.model_dump(exclude={"login", "tables", "sample", "unchanged"}),
            before=before,
            projections=dict(preserved=(pin, pin), **extra),
        )

    def api(self) -> Row:
        return unpack(self.setup, self.learned, self.fetch())

    def database(self) -> tuple[Row, Row]:
        schema, rows, extra = capture(self.lab.sql, self.setup, self.projection, self.streams or {})
        values, stable = project(self.setup, self.learned, schema, rows)
        if self.streams is None:
            extra = self.checks() if self.checks is not None else self.lab.extra_checks()
        if "preserved" in extra:
            raise ValueError("Reserved check")
        return values, dict(preserved=stable, **extra)

    def revision(self) -> str:
        return str(self.lab.revision())


def offer(observed: Row, binding: Row) -> Row:
    return dict(
        **observed["offer"],
        tables={
            name: dict(primary=spec["primary"], columns=sorted(spec["columns"]))
            for name, spec in binding["schema"].items()
        },
    )


def compile_review(study: Row, proposal: Row) -> Row:
    plan = SpaEdit.model_validate_json(json.dumps(study["plan"]))
    profile = SpaSetup.model_validate_json(json.dumps(study["profile"]))
    binding = study["learned"]
    obs = study["observation"]
    if (
        profile.model_dump(exclude={"login", "tables", "sample", "unchanged"})
        != plan.model_dump(exclude={"version", "before", "projections"})
        or set(profile.tables) != set(binding["schema"])
        or binding["table"] not in profile.tables
        or set(plan.before) != set(profile.changes).union(profile.unchanged)
        or set(binding["columns"]) != set(plan.before)
        or set(obs["proof"]) != set(plan.before)
        or len(set(obs["proof"].values())) != len(plan.before)
        or obs["offer"]["change"] != sorted(plan.changes)
        or "preserved" not in plan.projections
    ):
        raise ValueError("Observed edit no longer matches the reviewed profile")
    expected = {name: binding["columns"][name] for name in plan.changes}
    if (
        set(proposal) != {"table", "columns", "fields", "submit"}
        or proposal["table"] != binding["table"]
        or proposal["columns"] != expected
    ):
        raise ValueError("Proposed storage mapping conflicts with the independent sample")
    choice = Selection(fields=proposal["fields"], submit=proposal["submit"])
    choice.validate_against(plan, obs["proof"], obs["offer"]["buttons"])
    selected = dict(
        fields=obs["offer"]["fields"], proof=obs["proof"], button={choice.submit: plan.submit}
    )
    return dict(
        format="spa-draft/1",
        source=study["source"],
        profile=study["profile"],
        binding=study["binding"],
        learned=binding,
        plan=study["plan"],
        selected=selected,
        choice=choice.model_dump(),
        order=list(choice.fields),
    )


def review(folder: Path) -> Row:
    study = read(folder / "study.json")
    proposal = read(folder / "setup/proposal.json")
    report = compile_review(study, proposal)
    if report != read(folder / "draft.json"):
        raise ValueError("Changed draft")
    return report


def spa_draft(folder: Path) -> None:
    """Inspect a generated draft and its approval fingerprint. No application or model calls."""
    try:
        draft = review(folder.absolute())
        plan = draft["plan"]
        binding = draft["learned"]
        started = (folder / "run").exists()
        report = dict(
            status="RUN_DIRECTORY_PRESENT" if started else "DRAFT",
            read_only=True,
            digest=sha(draft),
            role=plan["role"],
            page=plan["page"],
            write=[plan["method"], plan["endpoint"]],
            sample=draft["profile"]["sample"],
            changes=sorted(plan["changes"]),
            proposed={
                name: {"from": plan["before"][name], "to": plan["changes"][name]}
                for name in draft["order"]
            },
            keep=sorted(set(plan["before"]) - set(plan["changes"])),
            controls=draft["choice"],
            table=binding["table"],
            columns=binding["columns"],
            api_path=binding["path"],
            checks=sorted(plan["projections"]),
            tables=sorted(binding["schema"]),
            links=binding["schema"][binding["table"]]["references"],
            review_file=str(folder / "draft.json"),
            scope_per_attempt={"max_business_writes": 1, "restore_required": True},
        )
    except Exception:
        raise typer.BadParameter("Review the draft, proposal and observed evidence") from None
    typer.echo(json.dumps(report, ensure_ascii=False))
