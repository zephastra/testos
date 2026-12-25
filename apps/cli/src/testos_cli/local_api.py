"""Reviewable JSON checks for isolated, public, read-only HTTP targets."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from uuid import uuid4

import httpx
import typer
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)
from testos_gui.tour import ROUTE

from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]
Key = Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_-]{0,47}$")]
Kind = Literal["integer", "boolean", "string", "number", "object", "array"]
TYPES: dict[str, tuple[type, ...]] = {
    "integer": (int,),
    "boolean": (bool,),
    "string": (str,),
    "number": (int, float),
    "object": (dict,),
    "array": (list,),
}


class Bound(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    minimum: int | float | None = None
    maximum: int | float | None = None

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if (
            self.minimum is None
            and self.maximum is None
            or (
                self.minimum is not None
                and self.maximum is not None
                and self.minimum > self.maximum
            )
        ):
            raise ValueError("Missing or inverted bounds")
        return self


def required(schema: Record) -> tuple[dict[str, Kind], dict[str, Bound]]:
    fields: dict[str, Kind] = {}
    bounds = {}

    def expand(node: Record, prefix: str, depth: int) -> None:
        keys = node.get("required", [])
        if not isinstance(keys, list) or len(keys) != len(set(keys)):
            raise ValueError("Invalid required fields")
        for key in keys:
            if (
                not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,47}", key)
                or depth > 4
                or len(fields) >= 24
            ):
                raise ValueError("Unsupported field")
            field = node["properties"][key]
            if any(
                k in field
                for k in ("$ref", "allOf", "oneOf", "anyOf", "exclusiveMinimum", "exclusiveMaximum")
            ) or field.get("nullable"):
                raise ValueError("Needs explicit review")
            path = prefix + key
            kind = field["type"]
            fields[path] = kind
            low, high = {
                "integer": ("minimum", "maximum"),
                "number": ("minimum", "maximum"),
                "string": ("minLength", "maxLength"),
                "array": ("minItems", "maxItems"),
            }.get(kind, ("", ""))
            if low and (low in field or high in field):
                bounds[path] = Bound(minimum=field.get(low), maximum=field.get(high))
            if kind == "object":
                expand(field, path + ".", depth + 1)

    expand(schema, "", 1)
    return fields, bounds


class Get(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str = Field(max_length=140)
    status: int = Field(default=200, ge=200, le=499)
    bounds: dict[str, Bound] = Field(default_factory=dict, max_length=24)
    fields: dict[str, Kind] = Field(default_factory=dict, max_length=24)
    expect: dict[Key, int | bool | str | None] = Field(default_factory=dict, max_length=24)
    same: list[Key] = Field(default_factory=list, max_length=12)
    previous_id: Key | None = None
    allowed_ids: list[Annotated[int, Field(ge=0, le=10**9)]] = Field(
        default_factory=list, max_length=12
    )

    @model_serializer(mode="wrap")
    def serialize(self, handler: SerializerFunctionWrapHandler) -> Record:
        data: Record = handler(self)
        if not self.bounds:
            data.pop("bounds", None)
        return data

    @model_validator(mode="after")
    def validate_get(self) -> Self:
        if (
            self.status in (204, 205)
            or 300 <= self.status < 400
            or not (self.fields or self.expect or self.same)
        ):
            raise ValueError("A JSON response needs a check")
        if self.previous_id:
            if self.path.count("{id}") != 1 or not self.allowed_ids:
                raise ValueError("Select the public numeric IDs to allow")
        elif self.allowed_ids or "{id}" in self.path:
            raise ValueError("Unbound ID parameter")
        if not ROUTE.fullmatch(self.path.replace("{id}", "0")):
            raise ValueError("Only simple absolute paths are supported")
        if any(
            not re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_-]{0,47}(?:\.[A-Za-z_][A-Za-z0-9_-]{0,47}){0,3}", name
            )
            or ("." in name and self.fields.get(name.rsplit(".", 1)[0]) != "object")
            for name in self.fields
        ):
            raise ValueError("Invalid required field path")
        for name, limits in self.bounds.items():
            if self.fields.get(name) not in {"number", "integer", "array", "string"}:
                raise ValueError("Bounds require an approved field type")
            if self.fields[name] in ("array", "string") and any(
                n is not None and (type(n) is not int or n < 0)
                for n in (limits.minimum, limits.maximum)
            ):
                raise ValueError("Invalid length range")
        for key in (*self.fields, *self.expect, *self.same, self.previous_id or ""):
            if re.search(
                "token|secret|password|cookie|authorization|credential|api_?key", key, re.I
            ):
                raise ValueError("Use public fields only")
        for key, val in self.expect.items():
            if isinstance(val, str) and not re.fullmatch(r"[\w .-]{0,64}", val):
                raise ValueError("Only short public markers are supported")
            if key in self.fields and type(val) not in TYPES[self.fields[key]]:
                raise ValueError("Contradictory type and value")
        return self


class ApiPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1] = 1
    origin: str
    steps: list[Get] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def scope(self) -> Self:
        if not re.fullmatch(r"http://127\.0\.0\.1:[1-9]\d{3,4}", self.origin, re.ASCII):
            raise ValueError("Use a loopback origin with an explicit port")
        if not 1024 <= int(self.origin.split(":")[-1]) <= 65535:
            raise ValueError("Invalid port")
        if self.steps[0].previous_id or self.steps[0].same:
            raise ValueError("Missing previous step")
        return self


def draft(doc: Record) -> Record:
    """Extract candidates only. Never follow references or use server URLs from a spec."""
    if not str(doc.get("openapi", "")).startswith("3.") or not isinstance(doc.get("paths"), dict):
        raise ValueError("Expected OpenAPI 3 JSON")
    proposals = []
    gaps = []
    for i, (path, item) in enumerate(doc["paths"].items()):
        if (
            isinstance(item, dict)
            and "get" in item
            and set(item) & {"post", "put", "patch", "delete", "head", "trace", "options"}
        ):
            gaps.append([i, "Only GET is reviewed. Other methods skipped."])
        if not isinstance(item, dict) or not isinstance(item.get("get"), dict):
            gaps.append([i, "No inline GET"])
            continue
        op = item["get"]
        if (
            not ROUTE.fullmatch(path)
            or op.get("security", doc.get("security"))
            or op.get("parameters")
            or item.get("parameters")
            or op.get("requestBody")
        ):
            gaps.append([i, "Needs parameters, authentication or path review"])
            continue
        try:
            schema = op["responses"]["200"]["content"]["application/json"]["schema"]
            if (
                schema.get("type") != "object"
                or not isinstance(schema.get("required"), list)
                or "$ref" in item
                or "$ref" in op
                or "$ref" in schema
            ):
                raise ValueError("Missing inline JSON schema")
            if any("$ref" in schema["properties"][key] for key in schema["required"]):
                raise ValueError("A referenced field needs review")
            fields, bounds = required(schema)
            check = Get(path=path, fields=fields, bounds=bounds)
        except (KeyError, TypeError, ValueError, AttributeError):
            gaps.append([i, "Unsupported or missing required JSON fields"])
            continue
        proposals.append(check.model_dump(exclude_defaults=True))
    return dict(
        status="DRAFT",
        steps=proposals,
        gaps=gaps,
        scope="GET 200, required inline object fields and numeric or size bounds. "
        "Select up to 8, supply a local "
        "origin and review expectations. No request sent.",
    )


def _object(pairs: Iterable[tuple[str, Any]]) -> Record:
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("Duplicate JSON key")
        obj[k] = v
    return obj


def decode(payload: bytes) -> Record:
    data = json.loads(payload.decode("utf-8-sig"), object_pairs_hook=_object)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    json.dumps(data, allow_nan=False)
    return data


def path_for(step: Get, previous: Record) -> str | None:
    if not step.previous_id:
        return step.path
    value = previous.get(step.previous_id)
    if type(value) is not int or value not in step.allowed_ids:
        return None
    return step.path.replace("{id}", str(value))


def mismatches(step: Get, obj: Record, previous: Record) -> list[str]:
    bad = []
    for key, kind in step.fields.items():
        actual: Any = obj
        for part in key.split("."):
            actual = actual.get(part) if type(actual) is dict else None
        if type(actual) not in TYPES[kind]:
            bad.append(f"type:{key}")
        elif key in step.bounds:
            limit = step.bounds[key]
            n = len(actual) if kind in ("string", "array") else actual
            if limit.minimum is not None and n < limit.minimum:
                bad.append(f"minimum:{key}")
            if limit.maximum is not None and n > limit.maximum:
                bad.append(f"maximum:{key}")
    for key, expected in step.expect.items():
        if key not in obj or type(obj[key]) is not type(expected) or obj[key] != expected:
            bad.append(f"value:{key}")
    for key in step.same:
        if (
            key not in previous
            or type(previous[key]) not in (int, str, bool)
            or type(obj.get(key)) is not type(previous[key])
            or obj[key] != previous[key]
        ):
            bad.append(f"previous:{key}")
    return bad


def check(
    plan: ApiPlan,
    *,
    observe: Callable[[int, Record], None] | None = None,
    observe_body: Callable[[int, bytes], None] | None = None,
    check_body: Callable[[int, bytes], bool] | None = None,
) -> Record:
    rows: list[Record] = []
    previous: Record = {}
    gate = "PASS"
    with httpx.Client(
        trust_env=False,
        follow_redirects=False,
        timeout=3,
        headers={"Accept-Encoding": "identity", "Accept": "application/json"},
    ) as client:
        for index, step in enumerate(plan.steps, 1):
            row: Record = {"step": index, "status": "NOT_RUN"}
            rows.append(row)
            if gate != "PASS":
                continue
            path = path_for(step, previous)
            if path is None:
                row.update(reason="unapproved_or_missing_id")
                gate = "INCONCLUSIVE"
                continue
            start = time.monotonic()
            try:
                client.cookies.clear()
                with client.stream("GET", plan.origin + path) as response:
                    row["http_status"] = response.status_code
                    if response.status_code != step.status:
                        gate = "BLOCK"
                        row.update(status=gate, reason="status")
                        continue
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ValueError("Unsupported response encoding")
                    buf = bytearray()
                    for chunk in response.iter_raw():
                        if len(buf) + len(chunk) > 524288 or time.monotonic() - start > 5:
                            raise ValueError("Response budget exceeded")
                        buf.extend(chunk)
                    try:
                        obj = decode(bytes(buf))
                    except (ValueError, RecursionError):
                        gate = "BLOCK"
                        row.update(status=gate, reason="expected_json_object")
                        continue
                    errors = mismatches(step, obj, previous)
                    gate = "BLOCK" if errors else "PASS"
                    row.update(status=gate, failures=errors)
                    if check_body and not errors and not check_body(index, bytes(buf)):
                        gate = "BLOCK"
                        row.update(status=gate, reason="response_records")
                        continue
                    if observe and not errors:
                        observe(index, obj)
                    if observe_body and not errors:
                        observe_body(index, bytes(buf))
                    previous = obj
            except (httpx.HTTPError, ValueError, OSError) as exc:
                gate = "INCONCLUSIVE"
                row.update(status=gate, reason=type(exc).__name__)
            finally:
                row["elapsed_ms"] = round((time.monotonic() - start) * 1000, 2)
    return dict(gate=gate, steps=rows, release="UNDECIDED")


def binding(project: Path, plan: ApiPlan) -> Record:
    return dict(
        format="local-api/1",
        project=fingerprint(str(project.resolve())),
        httpx=httpx.__version__,
        spec=plan.model_dump(mode="json"),
    )


def api_check(
    file: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option(""),
    openapi: bool = typer.Option(False, "--openapi"),
) -> None:
    """Import an OpenAPI 3 JSON draft or review and run a local JSON GET plan."""
    try:
        if file.stat().st_size > 2**20:
            raise ValueError("Plan too large")
        raw = decode(file.read_bytes())
        if openapi:
            if approve:
                raise ValueError("Drafts cannot execute")
            typer.echo(json.dumps(draft(raw), indent=2))
            return
        plan = ApiPlan.model_validate(raw)
        scope = binding(project, plan)
        digest = fingerprint(scope)
        if not approve:
            typer.echo(
                json.dumps(
                    dict(
                        status="PREVIEW",
                        digest=digest,
                        next="Review all public GET requests. Repeat with --approve <digest>.",
                        **scope,
                    ),
                    indent=2,
                )
            )
            return
        if digest != approve:
            raise ValueError("Changed scope")
        rid = uuid4().hex
        folder = home(project) / "api" / rid
        folder.mkdir(parents=True)
        (folder / "plan.json").write_text(json.dumps(scope), encoding="utf8")
        result = dict(id=rid, plan=digest, **check(plan))
        (folder / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")
        typer.echo(
            json.dumps(dict(**result, sha=fingerprint(result), folder=str(folder)), indent=2)
        )
    except (KeyError, ValueError, TypeError, RecursionError, OSError) as exc:
        typer.echo("INCONCLUSIVE: check JSON plan, loopback scope and approval digest", err=True)
        raise typer.Exit(2) from exc
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))
