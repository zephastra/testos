"""Compare records from a live API, an export or an isolated job to a reviewed reference."""

import json
import re
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import InvalidOperation
from pathlib import Path
from typing import Any, Self

import typer
from pydantic import BaseModel, ConfigDict, model_validator
from testos_contracts import ExecutionRequest
from testos_driver_sdk import DriverContext

from . import data_job, local_api
from .data_job import Job, digest
from .file_checks import LIMIT, Rules, catalog, records, scalar
from .local_fixture import regular
from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]


class DataPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    rules: Rules
    reference: str
    export: str | None = None
    api: local_api.ApiPlan | None = None
    job: Job | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if sum(v is not None for v in (self.export, self.api, self.job)) != 1:
            raise ValueError("Choose one observation source")
        if not self.rules.unique or self.api and self.rules.kind != "json-records":
            raise ValueError("Need unique keys and compatible source")
        names = [self.reference]
        if self.export is not None:
            names.append(self.export)
        if self.job:
            names.extend([self.job.input, self.job.script])
        if len({n.lower() for n in names}) != len(names) or any(
            not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,94}[A-Za-z0-9_-]", n) for n in names
        ):
            raise ValueError("Use separate files beside the plan")
        return self


def sample(root: Path, name: str) -> bytes:
    path = root / name
    regular(path)
    with path.open("rb") as fd:
        data = fd.read(LIMIT + 1)
    if not data or len(data) > LIMIT:
        raise ValueError("Use a bounded sample")
    return data


def observe(
    data: bytes, rules: Rules, folder: Path
) -> tuple[list[Row], dict[tuple[Any, ...], tuple[Any, ...]]]:
    driver = catalog(data).create(rules.kind)
    spec = ExecutionRequest(kind=rules.kind, spec=rules.model_dump())
    budget = driver.validate(spec)
    ctx = DriverContext(
        "data-check", folder, datetime.now(UTC) + timedelta(seconds=budget.duration_seconds)
    )
    if not driver.self_test().available:
        raise ValueError("Plugin unavailable")
    driver.prepare(ctx)
    try:
        result = driver.execute(ctx, spec)
    finally:
        driver.cleanup(ctx)
    if result.error or not result.checks:
        raise ValueError("Missing checks")
    checks = [c.model_dump() for c in result.checks]
    if any(not c.passed for c in result.checks):
        return checks, {}
    indexed = {}
    for raw in records(data, rules):
        typed = {
            k: scalar(raw[k], typ, rules.kind == "csv-export") for k, typ in rules.columns.items()
        }
        key = tuple(typed[k] for k in rules.unique)
        if key in indexed:
            raise ValueError("Ambiguous row")
        indexed[key] = tuple(typed.values())
    return checks, indexed


def compare(
    expected: dict[tuple[Any, ...], tuple[Any, ...]], actual: dict[tuple[Any, ...], tuple[Any, ...]]
) -> Row:
    changed = [0] * len(next(iter(expected.values())))
    positions = {key: n for n, key in enumerate(actual, 1)}
    changed_rows: list[int] = []
    missing_rows: list[int] = []
    count = 0
    for n, key in enumerate(expected, 1):
        if key not in actual:
            if len(missing_rows) < 8:
                missing_rows.append(n)
            continue
        if expected[key] != actual[key]:
            count += 1
            if len(changed_rows) < 8:
                changed_rows.append(positions[key])
            for index, (left, right) in enumerate(zip(expected[key], actual[key], strict=True)):
                changed[index] += int(left != right)
    return dict(
        expected_rows=len(expected),
        observed_rows=len(actual),
        missing=len(expected.keys() - actual.keys()),
        unexpected=len(actual.keys() - expected.keys()),
        changed=count,
        changed_by_column=changed,
        changed_output_rows=changed_rows,
        missing_reference_rows=missing_rows,
        unexpected_output_rows=[v for k, v in positions.items() if k not in expected][:8],
    )


def run_source(
    plan: DataPlan, program: bytes, source: bytes, files: dict[str, bytes]
) -> tuple[Row, bytes | None]:
    if plan.api:
        bodies = []

        def collect(index: int, body: bytes) -> None:
            if plan.api and index == len(plan.api.steps):
                bodies.append(body)

        report = local_api.check(plan.api, observe_body=collect)
        return dict(api=report), bodies[0] if len(bodies) == 1 else None
    if plan.job:
        job, data = data_job.execute(plan.job, program, source, files)
        return dict(job=job), data
    return {}, source


def evaluate(facts: Row) -> str:
    if "error" in facts:
        return "INCONCLUSIVE"
    if "api" in facts:
        api = facts["api"]
        if api["gate"] == "BLOCK":
            return "BLOCK"
        if (
            api["gate"] != "PASS"
            or not api["steps"]
            or any(s["status"] != "PASS" for s in api["steps"])
        ):
            return "INCONCLUSIVE"
    if "job" in facts:
        job = facts["job"]
        if "error" in job or job["cleanup"] != "VERIFIED" or job.get("exit") is None:
            return "INCONCLUSIVE"
        if job["exit"] in (124, 137, 143):
            return "INCONCLUSIVE"
        if (
            job["exit"] != 0
            or job["entries"] != job.get("expected_entries", 3)
            or ("expected_entries" in job and job.get("sources_unchanged") is not True)
            or not job["input_unchanged"]
            or not job["script_unchanged"]
            or not job["output_present"]
        ):
            return "BLOCK"
    if not facts.get("checks") or not facts.get("output_sha"):
        return "INCONCLUSIVE"
    if any(c["passed"] is not True for c in facts["checks"]):
        return "BLOCK"
    diff = facts.get("difference")
    if not diff or not diff["expected_rows"] or not diff["changed_by_column"]:
        return "INCONCLUSIVE"
    if (
        diff["expected_rows"] != diff["observed_rows"]
        or any(diff["changed_by_column"])
        or any(diff[k] for k in ("missing", "unexpected", "changed"))
    ):
        return "BLOCK"
    return "PASS"


def verified(folder: Path, pin: str) -> Row:
    receipt = read(folder / "receipt.json")
    record = read(folder / "approval.json")
    if (
        fingerprint(receipt) != pin
        or receipt["approval"] != fingerprint(record)
        or record["format"] != "data-check/1"
        or receipt["gate"] != evaluate(receipt["facts"])
        or receipt["release"] != "UNDECIDED"
    ):
        raise ValueError("Changed result")
    return record


def perform(
    plan: Path,
    folder: Path,
    approve: str | None = None,
    previous: Path | None = None,
    previous_sha: str | None = None,
) -> Row:
    """Preview or approve one local data check. Use a new result folder for each run."""
    folder = folder.absolute()
    try:
        config = DataPlan.model_validate(read(plan.absolute()))
        root = plan.absolute().parent
        rules = config.rules
        reference = sample(root, config.reference)
        _, expected = observe(reference, rules, folder)
        if not expected:
            raise ValueError("Invalid reference")
        source = program = b""
        files: dict[str, bytes] = {}
        mode = "api" if config.api else "export"
        if config.job:
            mode = "job"
            source = sample(root, config.job.input)
            program = sample(root, config.job.script)
            total = 0
            for name in config.job.sources:
                files[name] = sample(root / "app", name)
                total += len(files[name])
                if total > LIMIT:
                    raise ValueError("Source bundle too large")
        elif config.export:
            source = sample(root, config.export)
        criteria: Row = dict(
            mode=mode,
            rules=rules.model_dump(),
            order=list(rules.columns),
            reference=digest(reference),
            plugin=catalog(b"").manifest(rules.kind).version,
        )
        subject: str | dict[str, str] | None = None
        if config.api:
            criteria["api"] = local_api.binding(root, config.api)
        elif config.job:
            criteria.update(
                image=config.job.image,
                wsl=config.job.wsl,
                input=digest(source),
                supervisor=digest((data_job.BUNDLED if files else data_job.SUPERVISOR).encode()),
            )
            if files:
                criteria.update(launcher=digest(program), sources=list(files))
                subject = {name: digest(body) for name, body in files.items()}
            else:
                subject = digest(program)
        else:
            subject = digest(source)
        if previous is not None and previous_sha:
            parent = verified(previous.absolute(), previous_sha)
            if parent["criteria"] != criteria:
                raise ValueError("Changed test criteria")
        elif previous is not None or previous_sha is not None:
            raise ValueError("Need the previous receipt and digest together")
        binding = dict(
            format="data-check/1",
            criteria=criteria,
            subject=subject,
            parent=previous_sha,
            project=fingerprint(str(root.resolve())),
            source_files=config.model_dump(exclude={"api", "rules"})
            if files
            else config.model_dump(exclude={"api": True, "rules": True, "job": {"sources"}}),
        )
        if previous and parent["project"] != binding["project"]:
            raise ValueError("Changed project")
        pin = fingerprint(binding)
        if approve is None:
            return dict(status="PREVIEW", digest=pin, **binding)
        if approve != pin or folder.resolve() != folder:
            raise ValueError("Changed plan")
        folder.mkdir()
        write(folder / "approval.json", binding)
    except (KeyError, ValueError, TypeError, RecursionError, OSError, InvalidOperation) as exc:
        raise typer.BadParameter(
            "Check plan, local files, prior evidence, approval and fresh folder"
        ) from exc

    facts: Row = {}
    try:
        facts, data = run_source(config, program, source, files)
        if data is not None:
            facts["output_sha"] = digest(data)
            checks, actual = observe(data, rules, folder)
            facts["checks"] = checks
            if actual:
                facts["difference"] = compare(expected, actual)
    except (
        KeyError,
        ValueError,
        TypeError,
        RecursionError,
        OSError,
        InvalidOperation,
        subprocess.SubprocessError,
    ) as exc:
        facts["error"] = type(exc).__name__
    report: Row = dict(approval=pin, gate=evaluate(facts), release="UNDECIDED", facts=facts)
    write(folder / "receipt.json", report)
    return dict(digest=fingerprint(report), **report)


def data_check(
    plan: Path,
    folder: Path,
    approve: str | None = None,
    previous: Path | None = None,
    previous_sha: str | None = None,
) -> None:
    """Preview or approve one local data check. Use a new result folder for each run."""
    report = perform(plan, folder, approve, previous, previous_sha)
    typer.echo(json.dumps(report))
    if approve is None:
        return
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(report["gate"], 2))


def data_result(folder: Path, pin: str) -> None:
    """Check receipt integrity offline without executing the source again."""
    try:
        verified(folder.absolute(), pin)
        result = read(folder.absolute() / "receipt.json")
        if fingerprint(result) != pin:
            raise ValueError("Changed evidence")
    except (ValueError, KeyError, OSError, TypeError, RecursionError) as exc:
        raise typer.BadParameter("Review the original data receipt and digest") from exc
    typer.echo(json.dumps(dict(integrity="VERIFIED", **result)))
