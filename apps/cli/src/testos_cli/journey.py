"""A local agent suggests intent. The operator alone binds the service and the data copy."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer
from pydantic import Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from . import (
    api_flow,
    correlation,
    flow_draft,
    flow_observer,
    local_api,
    managed_sequence,
    monitors,
)
from .local_retest import read
from .project_scan import LANG, PRIVATE, fingerprint, scan
from .rule_check import citation
from .state_check import ERRORS, Strict

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]
FILE = "testos-journey.json"


class Suggestion(Strict):
    method: str
    status: int | None = Field(default=None, ge=100, le=599)
    path: str
    body: dict[local_api.Key, api_flow.Scalar] = Field(default_factory=dict)
    expect: dict[local_api.Key, api_flow.Scalar] = Field(min_length=1)
    effects: list[api_flow.Effect] = Field(default_factory=list, max_length=16)
    source: int | None = None
    id_field: local_api.Key | None = None
    allowed_id: int | None = None
    observe: monitors.Mode | None = None
    correlate: correlation.Correlation | None = None
    workers: int = Field(default=1, ge=1, le=4)
    conflicts: int = Field(default=0, ge=0, le=3)
    stable_ms: int = Field(default=0, ge=0, le=3000)

    @model_validator(mode="after")
    def explicit_parallel(self) -> Suggestion:
        if self.workers > 1 and "conflicts" not in self.model_fields_set:
            raise ValueError("Declare the expected HTTP 409 count, even if zero")
        return self

    @model_serializer(mode="wrap")
    def serialize(self, handler: SerializerFunctionWrapHandler) -> Row:
        result: Row = handler(self)
        for key, default in (("workers", 1), ("conflicts", 0), ("stable_ms", 0)):
            if key == "conflicts" and self.workers > 1:
                continue
            if result.get(key) == default:
                result.pop(key)
        if self.status is None:
            result.pop("status", None)
        if self.correlate is None:
            result.pop("correlate", None)
        return result


class Draft(Strict):
    sources: list[str] = Field(default_factory=list, max_length=16)
    document: str
    line: int = Field(ge=1)
    steps: list[Suggestion] = Field(min_length=2, max_length=8)


class Basis(Draft):
    quote: str
    sha: str


def guide(root: Path) -> Row:
    from .async_observation import present

    database = "sqlite"
    if flow_observer.registered(root):
        try:
            cfg = flow_observer.configured(root)
            flow_observer.reader(cfg)
            database = cfg.engine
        except (*ERRORS, ImportError, RuntimeError):
            database = "unavailable"
    return dict(
        configuration=dict(
            database=database,
            effect_values="typed" if database == "sqlite" else "exact_text_or_null",
            queue_profile=present(root, "queue"),
            cache_profile=present(root, "eventual"),
            live_access_checked=False,
        ),
        draft_present=(root / FILE).is_file(),
        proposal=dict(objective="journey"),
        instruction="Read only approved public requirements and the local OpenAPI 3 contract. "
        "Ask if expected outcomes or allowed effects are unclear. Never infer them "
        "from implementation. "
        "Draft testos-journey.json without overwriting user work. Use document, line (1-based), "
        "steps (2..8). Each needs method, path exactly as declared, body for required "
        "synthetic inputs, "
        "expect for exact public response fields. Optional status must match the contract. "
        "For writes add effects "
        "[{table,change:insert/update/delete,row}] "
        "with complete key and expected columns. For {id} add source (earlier step "
        "number), id_field, allowed_id. "
        "Optional sources: project-relative public code paths relevant to future reruns. "
        "Optional observe: mongodb/websocket/grpc/docker uses a preconfigured independent "
        "read-only observer. "
        "Repeat writes only with workers (2..4), conflicts (HTTP 409 count, even zero) and "
        "one net effect per key. Up to 12 requests. Use an independent concurrency rule. "
        "Optional stable_ms checks the closed batch and cache for later changes. "
        "On one write optionally add correlate: {response, effect (1-based), column, "
        "cache_column (optional)}. Match an approved response ID to a persisted field, "
        "a single-column primary key, a dedicated Redis receipt batch and optionally "
        "a cache at batch close. Requires "
        "local operator profiles. Use exact text or null in effect rows for PostgreSQL "
        "and MySQL, typed values for SQLite. Keep API types unchanged. Never guess a mapping. "
        "No addresses, credentials or grants. Call propose_test_plan with objective "
        "journey. Await local review.",
    )


def compile_steps(root: Path, basis: Basis) -> tuple[str, list[managed_sequence.Action]]:
    doc, options = flow_draft.contract(root)
    steps: list[managed_sequence.Action] = []
    if sum(s.workers for s in basis.steps) > 12:
        raise ValueError("Limit of twelve requests")
    for item in basis.steps:
        if (
            item.conflicts >= item.workers
            or item.workers > 1
            and (item.method == "GET" or not item.effects)
        ):
            raise ValueError("Require a successful write and one declared net change")
        if item.stable_ms and not item.correlate:
            raise ValueError("Stability requires a linked batch")
        choices = [o for o in options if (item.method, item.path) == (o["method"], o["path"])]
        if len(choices) != 1:
            raise ValueError("Use one observed operation")
        op = choices[0]
        if item.status is not None and item.status != op["status"]:
            raise ValueError("Status must match the observed operation")
        if item.body.keys() != op["inputs"].keys() or not item.expect.keys() <= op["fields"].keys():
            raise ValueError("Require observed input and output fields")
        for name, value in item.body.items():
            spec = op["inputs"][name]
            if type(value) not in local_api.TYPES[spec["type"]]:
                raise ValueError("Invalid synthetic input")
            if "enum" in spec and not any(
                type(v) is type(value) and v == value for v in spec["enum"]
            ):
                raise ValueError("Input outside enum")
            if type(value) is int and not spec.get("minimum", -(10**12)) <= value <= spec.get(
                "maximum", 10**12
            ):
                raise ValueError("Input outside range")
            if isinstance(value, str) and not spec.get("minLength", 0) <= len(value) <= spec.get(
                "maxLength", 64
            ):
                raise ValueError("Invalid input length")
        api_flow.public(item.expect)
        if op["dynamic"]:
            if (
                not item.source
                or not 1 <= item.source <= len(steps)
                or not item.id_field
                or item.allowed_id is None
            ):
                raise ValueError("Missing earlier approved ID")
            prior = steps[item.source - 1].check
            if (
                prior.fields.get(item.id_field) != "integer"
                or prior.expect.get(item.id_field) != item.allowed_id
            ):
                raise ValueError("ID must match a pinned response field")
        elif any(x is not None for x in (item.source, item.id_field, item.allowed_id)):
            raise ValueError("Unexpected dependency")
        steps.append(
            managed_sequence.Action.model_validate(
                dict(
                    method=item.method,
                    body=item.body,
                    check=dict(
                        path=item.path,
                        fields=op["fields"],
                        status=op["status"],
                        expect=item.expect,
                        previous_id=item.id_field,
                        allowed_ids=[] if item.allowed_id is None else [item.allowed_id],
                    ),
                    effects=item.effects,
                    source=item.source,
                    workers=item.workers,
                    conflicts=item.conflicts,
                )
            )
        )
    if not any(s.effects for s in steps):
        raise ValueError("Use read-only API checks instead")
    return doc, steps


def implementation(files: dict[str, bytes], draft: Draft) -> dict[str, str]:
    if len(set(draft.sources)) != len(draft.sources) or any(
        name not in files or Path(name).suffix.lower() not in LANG for name in draft.sources
    ):
        raise ValueError("Select known public source files")
    return {name: hashlib.sha256(files[name]).hexdigest() for name in draft.sources}


def reference(root: Path, draft: Draft) -> Basis:
    files: dict[str, bytes] = {}
    scan(root, inventory=files)
    implementation(files, draft)
    quote = citation(files, draft.document, draft.line)
    return Basis(
        **draft.model_dump(), quote=quote, sha=hashlib.sha256(files[draft.document]).hexdigest()
    )


def scope(root: Path, basis: Basis) -> Row:
    from . import (
        async_observation,
        concurrent_method,
        consistency_method,
        local_fixture,
        queue_method,
        redis_reader,
        trace_check,
    )

    database: Row = {"engine": "sqlite"}
    if flow_observer.registered(root):
        cfg = flow_observer.configured(root)
        flow_observer.reader(cfg)
        database = dict(
            engine=cfg.engine, profile=fingerprint(cfg.model_dump()), query=fingerprint(cfg.query())
        )
    return dict(
        database=database,
        engine=fingerprint(
            [
                hashlib.sha256(Path(mod).read_bytes()).hexdigest()
                for mod in (
                    __file__,
                    flow_draft.__file__,
                    flow_observer.__file__,
                    managed_sequence.__file__,
                    api_flow.__file__,
                    local_api.__file__,
                    concurrent_method.__file__,
                    consistency_method.__file__,
                    correlation.__file__,
                    async_observation.__file__,
                    redis_reader.__file__,
                    queue_method.__file__,
                    trace_check.__file__,
                    local_fixture.__file__,
                )
            ]
        ),
        proof="journey-evidence/1",
        correlation=correlation.bind(root, basis.steps, server=database["engine"] != "sqlite"),
        observations={s.observe: monitors.bind(root, s.observe) for s in basis.steps if s.observe},
    )


def bind(root: Path, basis: Basis, flow: managed_sequence.Sequence) -> Row:
    expected = reference(root, Draft.model_validate(basis.model_dump(exclude={"quote", "sha"})))
    doc, steps = compile_steps(root, expected)
    if (
        basis != expected
        or flow.contract != doc
        or fingerprint([s.model_dump() for s in steps])
        != fingerprint([s.model_dump() for s in flow.steps])
    ):
        raise ValueError("Plan must match the original source and observed interface")
    result = scope(root, basis)
    if result["database"]["engine"] != (flow.observer or "sqlite"):
        raise ValueError("Changed database binding")
    return result


def proposed(
    link: Connection, recipe: str | None = None, asset: str | None = None
) -> tuple[Row, Basis | None]:
    root = link.bound_project()
    reply: Row = dict(objective="journey", execution="NOT_RUN", release="UNDECIDED", missing=[])
    missing = "public_journey_draft"
    try:
        if recipe is None:
            raw = read(root / FILE)
        else:
            from .inline_journey import expand

            missing = "inline_recipe_or_catalog"
            raw = expand(root, recipe, asset)
        content = json.dumps(raw, ensure_ascii=False)
        if len(content) > 24000 or PRIVATE.search(content):
            raise ValueError("Public drafts only")
        draft = Draft.model_validate(raw)
        missing = "independent_requirement"
        basis = reference(root, draft)
        missing = "observed_operations_inputs_expected_results_or_id"
        doc, steps = compile_steps(root, basis)
        if flow_observer.registered(root) and any(
            v is not None and type(v) is not str
            for s in steps
            for e in s.effects
            for v in e.row.values()
        ):
            missing = "exact_database_text_or_null"
            raise ValueError("Use exact database text or null")
        missing = "reviewed_observer_profile"
        pins = scope(root, basis)
        missing = "loopback_origin"
        entry = read(link.root / "target.json")
        if entry["connection"] != link.pin:
            raise ValueError("Different target")
        local_api.ApiPlan(origin=entry["origin"], steps=[s.check for s in steps])
        if pins["database"]["engine"] != "sqlite":
            missing = "observer_target_binding"
            flow_observer.configured(root, entry["origin"])
    except (*ERRORS, ImportError, AttributeError, IndexError):
        return dict(
            reply,
            status="NEEDS_INPUT",
            missing=[missing],
            next_step={
                "exact_database_text_or_null": "Use exact text or null for server database rows. "
                "Preserve API types and independently reviewed values.",
                "reviewed_observer_profile": "Check guide.journey.configuration and the "
                "approved mappings. Ask the operator to bind missing read-only profiles.",
                "observer_target_binding": "Ask the operator to check the database target.",
            }.get(missing, "Check guide.journey and the missing prerequisite."),
        ), None
    return dict(
        reply,
        status="DRAFT",
        steps=len(steps),
        writes=sum(s.workers for s in steps if s.method != "GET"),
        requests=sum(s.workers for s in steps),
        observations=list(pins["observations"]) + list(pins["correlation"].get("profiles", {})),
        scope=fingerprint([basis.model_dump(), doc, entry, pins]),
        next_step="Review the cited behavior, isolated target, permitted writes and independent "
        "expectations locally.",
    ), basis


def complete(
    link: Connection, reply: Row, recipe: str | None = None, asset: str | None = None
) -> Row:
    result, basis = proposed(link, recipe, asset)
    if result != reply or not basis:
        raise ValueError("Refresh the journey proposal")
    root = link.project
    target = read(link.root / "target.json")
    doc, steps = compile_steps(root, basis)
    if (
        target["connection"] != link.pin
        or fingerprint([basis.model_dump(), doc, target, scope(root, basis)]) != reply["scope"]
    ):
        raise ValueError("Changed proposal")
    origin = target["origin"]
    database: Row
    if flow_observer.registered(root):
        cfg = flow_observer.configured(root, origin)
        typer.echo(f"只读核对 {cfg.engine} 127.0.0.1:{cfg.port}/{cfg.database} · {cfg.tables}")
        typer.confirm("允许读取指定隔离副本基线？外部状态须自行恢复。", default=False, abort=True)
        database = dict(observer=cfg.engine)
    else:
        key, _, _ = flow_draft.sqlite_fixture(link)
        database = dict(fixture=key)
    watch = typer.prompt("额外监测不应变动的子目录（- 跳过）", default="-")
    flow = managed_sequence.Sequence(
        origin=origin, steps=steps, contract=doc, watch=None if watch == "-" else watch, **database
    )
    return dict(format="agent-plan/10", journey=basis.model_dump(), sequence=flow.model_dump())
