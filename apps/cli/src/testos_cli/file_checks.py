"""Local driver catalog for immutable response / export samples. No network or dynamic imports."""

import csv
import hashlib
import io
import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import typer
from pydantic import BaseModel, ConfigDict, Field, model_validator
from testos_contracts import (
    CheckObservation,
    DriverManifest,
    DriverResult,
    EngineProbe,
    ExecutionRequest,
    ExecutionResources,
)
from testos_driver_sdk import DriverContext, DriverRegistry

from .local_api import decode
from .local_fixture import regular
from .local_retest import read, write
from .project_scan import fingerprint

Kind = Literal["json-records", "csv-export", "json-lines"]
Key = Annotated[str, Field(min_length=1, max_length=96, pattern=r"^[^\x00-\x1f]+$")]
Scalar = Literal["integer", "string", "boolean", "number"]
LIMIT = 1024 * 1024
MAX_ROWS = 10000


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Kind
    path: list[Key] = Field(default_factory=list, max_length=8)
    columns: dict[Key, Scalar] = Field(min_length=1, max_length=128)
    unique: list[Key] = Field(default_factory=list, max_length=8)
    min_rows: int = Field(default=1, ge=1, le=MAX_ROWS)
    max_rows: int = Field(default=MAX_ROWS, ge=1, le=MAX_ROWS)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            self.min_rows > self.max_rows
            or len(set(self.unique)) != len(self.unique)
            or not set(self.unique) <= self.columns.keys()
            or (self.kind == "json-records") != bool(self.path)
        ):
            raise ValueError("Review the record path, row bounds and unique key")
        return self


def scalar(value: Any, expected: Scalar, text: bool) -> Any:
    if expected == "string" and isinstance(value, str) and value.strip():
        return value
    if expected == "boolean":
        if text and value in ("true", "false"):
            return value == "true"
        if type(value) is bool:
            return value
    if expected in ("integer", "number"):
        if text:
            if len(value) > 128 or not re.fullmatch(
                r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", value, re.ASCII
            ):
                raise ValueError
            if expected == "integer" and not re.fullmatch(r"-?\d+", value):
                raise ValueError
            return Decimal(value)
        if type(value) is int or (
            expected == "number" and isinstance(value, Decimal) and value.is_finite()
        ):
            return value
    raise ValueError


def records(payload: bytes, rules: Rules) -> list[dict[str, Any]]:
    if rules.kind == "json-lines":
        rows: list[dict[str, Any]] = []
        for line in payload.decode("utf-8-sig").removesuffix("\n").split("\n"):
            if len(rows) >= MAX_ROWS:
                raise ValueError("Row budget exceeded")
            decode(line.encode())
            rows.append(json.loads(line, parse_float=Decimal))
        return rows
    if rules.kind == "json-records":
        # Validate duplicate keys and non-finite numbers before parsing exact decimal keys.
        decode(payload)
        data = json.loads(payload.decode("utf-8-sig"), parse_float=Decimal)
        for key in rules.path:
            if not isinstance(data, dict) or key not in data:
                raise ValueError
            data = data[key]
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise ValueError
        return list(data)
    source = csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True)
    header = next(source, [])
    if (
        not header
        or len(header) > 512
        or len(set(header)) != len(header)
        or any(not k.strip() for k in header)
        or not rules.columns.keys() <= set(header)
    ):
        raise ValueError
    result = []
    for row in source:
        result.append(dict(zip(header, row, strict=True)))
        if len(result) > MAX_ROWS:
            break
    return result


def stopped(ctx: DriverContext) -> bool:
    return ctx.cancel_event.is_set() or datetime.now(UTC) >= ctx.deadline


def inspect_records(ctx: DriverContext, payload: bytes, rules: Rules) -> DriverResult:
    checks: list[CheckObservation] = []

    def check(name: str, ok: bool, **counts: int) -> None:
        checks.append(CheckObservation(index=len(checks), name=name, passed=ok, details=counts))

    if stopped(ctx) or len(payload) > LIMIT:
        return DriverResult(error="CANCELLED_OR_LIMIT")
    try:
        rows = records(payload, rules)
    except (ValueError, csv.Error, RecursionError, InvalidOperation):
        check("structure", False)
        return DriverResult(checks=checks)
    check("structure", True)
    check("row_count", rules.min_rows <= len(rows) <= rules.max_rows, observed=len(rows))
    if len(rows) > MAX_ROWS:
        return DriverResult(checks=checks)
    seen: set[tuple[Any, ...]] = set()
    duplicates = 0
    errors = [0] * len(rules.columns)
    for row in rows:
        if stopped(ctx):
            return DriverResult(error="CANCELLED_OR_LIMIT")
        parsed = {}
        for i, (key, typ) in enumerate(rules.columns.items()):
            try:
                parsed[key] = scalar(row.get(key), typ, rules.kind == "csv-export")
            except (ValueError, InvalidOperation):
                errors[i] += 1
        if rules.unique and set(rules.unique) <= parsed.keys():
            token = tuple(parsed[k] for k in rules.unique)
            duplicates += int(token in seen)
            seen.add(token)
    for i, count in enumerate(errors):
        check("column", count == 0, column_index=i, invalid_rows=count)
    if rules.unique:
        check("unique", duplicates == 0 and len(seen) == len(rows), duplicates=duplicates)
    return DriverResult(checks=checks)


class FileDriver:
    def __init__(self, manifest: DriverManifest, payload: bytes):
        self.manifest = manifest
        self.payload = payload

    def probe(self) -> EngineProbe:
        return EngineProbe(available=True, version=self.manifest.version)

    def self_test(self) -> EngineProbe:
        csv_file = self.manifest.id == "csv-export"
        rules = Rules.model_validate(
            dict(
                kind=self.manifest.id,
                path=["items"] if self.manifest.id == "json-records" else [],
                columns={"n": "integer"},
            )
        )
        ctx = DriverContext("self-test", Path("."), datetime.now(UTC) + timedelta(seconds=3))
        good = b"n\n1\n" if csv_file else b'{"items":[{"n":1}]}'
        bad = b"n\nfalse\n" if csv_file else b'{"items":[{"n":false}]}'
        if self.manifest.id == "json-lines":
            good, bad = b'{"n":1}\n{"n":2}\n', b'{"n":false}\n'
        results = [inspect_records(ctx, b, rules) for b in (good, bad)]
        ok = all(r.checks and not r.error for r in results) and [
            all(c.passed for c in r.checks) for r in results
        ] == [True, False]
        return EngineProbe(available=ok, version=self.manifest.version)

    def validate(self, request: ExecutionRequest) -> ExecutionResources:
        if (
            request.kind != self.manifest.id
            or Rules.model_validate(request.spec).kind != request.kind
        ):
            raise ValueError("Mismatched file plugin")
        return ExecutionResources(duration_seconds=10, concurrency=1, rate=0)

    def prepare(self, context: DriverContext) -> None:
        if stopped(context):
            raise ValueError("Cancelled")

    def execute(self, context: DriverContext, request: ExecutionRequest) -> DriverResult:
        self.validate(request)
        result = inspect_records(context, self.payload, Rules.model_validate(request.spec))
        return DriverResult(error="CANCELLED_OR_LIMIT") if stopped(context) else result

    def cleanup(self, context: DriverContext) -> None:
        pass


def catalog(payload: bytes) -> DriverRegistry:
    registry = DriverRegistry()
    for kind, title in (
        ("json-records", "JSON response records"),
        ("csv-export", "CSV export"),
        ("json-lines", "JSON Lines event records"),
    ):
        manifest = DriverManifest(
            id=kind,
            name=title,
            version="0.1.0",
            engine="python",
            kinds=[kind],
            capabilities={"offline": True},
            scenario_schema=Rules.model_json_schema(),
        )

        def factory(spec: DriverManifest = manifest) -> FileDriver:
            return FileDriver(spec, payload)

        registry.register(manifest, factory)
    return registry


def file_plugins() -> None:
    """List the local file plugins and run their positive and negative controls."""
    drivers = catalog(b"")
    probes = [
        dict(id=k, **drivers.create(k).self_test().model_dump(include={"available", "version"}))
        for k in drivers.list()
    ]
    typer.echo(json.dumps(probes))
    if not all(p["available"] for p in probes):
        raise typer.Exit(2)


def file_check(contract: Path, sample: Path, receipt: Path, verify: str | None = None) -> None:
    """Check a saved response or export. Use --verify DIGEST to replay a receipt."""
    try:
        rules = Rules.model_validate(read(contract.absolute()))
        regular(sample.absolute())
        with sample.open("rb") as f:
            data = f.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError
        driver = catalog(data).create(rules.kind)
        request = ExecutionRequest(kind=rules.kind, spec=rules.model_dump())
        if not driver.self_test().available:
            raise ValueError
        limits = driver.validate(request)
        ctx = DriverContext(
            "file-check",
            receipt.absolute().parent,
            datetime.now(UTC) + timedelta(seconds=limits.duration_seconds),
        )
        driver.prepare(ctx)
        try:
            result = driver.execute(ctx, request)
        finally:
            driver.cleanup(ctx)
        if result.error or not result.checks:
            raise ValueError
        status = "VERIFIED" if all(c.passed for c in result.checks) else "BLOCK"
        evidence = dict(
            scope="offline-file/1",
            plugin=rules.kind,
            version=driver.manifest.version,
            sample=hashlib.sha256(data).hexdigest(),
            contract=fingerprint([request.spec, list(rules.columns)]),
            checks=[c.model_dump() for c in result.checks],
            status=status,
        )
        digest = fingerprint(evidence)
        if verify is not None:
            if digest != verify or fingerprint(read(receipt.absolute())) != digest:
                raise ValueError
        else:
            write(receipt.absolute(), evidence)
    except (ValueError, OSError, RecursionError, InvalidOperation):
        typer.echo(
            json.dumps(dict(status="INCONCLUSIVE", reason="Check rules, files, limits and receipt"))
        )
        raise typer.Exit(2) from None
    typer.echo(
        json.dumps(
            dict(status=status, digest=digest, scope=evidence["scope"], checks=evidence["checks"])
        )
    )
    if status == "BLOCK":
        raise typer.Exit(1)
