"""Evaluate bounded local telemetry. No process control, queue access or load generation."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal

import typer
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Limits(Strict):
    format: Literal["trace-check/1"]
    kind: Literal["queue", "process", "latency"]
    reference: str
    candidate: str
    limit: int = Field(ge=0, le=10**9)

    @model_validator(mode="after")
    def names(self) -> "Limits":
        if self.reference.casefold() == self.candidate.casefold() or any(
            not re.fullmatch("[A-Za-z0-9_-]{1,72}[.]json", s)
            for s in (self.reference, self.candidate)
        ):
            raise ValueError("Use different local JSON filenames")
        return self


class QueueReference(Strict):
    submitted: list[str] = Field(min_length=1, max_length=2000)


class Delivery(Strict):
    id: str = Field(min_length=1, max_length=128)
    elapsed_ms: int = Field(ge=0)
    success: bool


class QueueTrace(Strict):
    closed: bool
    deliveries: list[Delivery] = Field(max_length=4000)


class Sample(Strict):
    elapsed_ms: int = Field(ge=0)
    rss_bytes: int = Field(gt=0)


class ProcessTrace(Strict):
    samples: list[Sample] = Field(min_length=2, max_length=4096)
    exit_code: int
    survivors: int = Field(ge=0)
    complete: bool


class ProcessReference(Strict):
    exit_code: int
    max_gap_ms: int = Field(gt=0)
    min_duration_ms: int = Field(gt=0)


class Latency(Strict):
    profile: str = Field(pattern="^[0-9a-f]{64}$")
    requests: int = Field(gt=0)
    failed: int = Field(ge=0)
    p95_us: int = Field(gt=0, le=10**12)
    valid: bool


def observe(plan: Limits, reference: Row, candidate: Row) -> Row:
    if plan.kind == "queue":
        source = QueueReference.model_validate(reference).submitted
        if len(set(source)) != len(source) or any(not i or len(i) > 128 for i in source):
            raise ValueError("Require distinct independent request IDs")
        trace = QueueTrace.model_validate(candidate)
        expected = set(source)
        actual = Counter(item.id for item in trace.deliveries)
        return dict(
            complete=trace.closed,
            expected=len(source),
            missing=len(expected - actual.keys()),
            unexpected=len(actual.keys() - expected),
            duplicates=sum(n - 1 for n in actual.values()),
            failed=sum(not item.success for item in trace.deliveries),
            late=sum(item.elapsed_ms > plan.limit for item in trace.deliveries),
        )
    if plan.kind == "process":
        scope = ProcessReference.model_validate(reference)
        samples = ProcessTrace.model_validate(candidate)
        times = [s.elapsed_ms for s in samples.samples]
        valid = (
            times[0] == 0
            and times[-1] >= scope.min_duration_ms
            and all(0 < b - a <= scope.max_gap_ms for a, b in zip(times, times[1:], strict=False))
        )
        return dict(
            complete=valid and samples.complete,
            peak_rss_bytes=max(s.rss_bytes for s in samples.samples),
            exit_matches=scope.exit_code == samples.exit_code,
            survivors=samples.survivors,
        )
    baseline = Latency.model_validate(reference)
    result = Latency.model_validate(candidate)
    comparable = (
        baseline.valid
        and not baseline.failed
        and result.valid
        and baseline.profile == result.profile
        and baseline.requests == result.requests
    )
    return dict(
        complete=comparable,
        baseline_us=baseline.p95_us,
        p95_us=result.p95_us,
        failed=result.failed,
        requests=result.requests,
    )


def verdict(plan: Limits, facts: Row) -> str:
    if facts["complete"] is not True:
        return "INCONCLUSIVE"
    if plan.kind == "queue":
        ok = all(
            facts[name] == 0 for name in ("missing", "unexpected", "duplicates", "failed", "late")
        )
    elif plan.kind == "process":
        ok = (
            facts["peak_rss_bytes"] <= plan.limit
            and facts["exit_matches"] is True
            and facts["survivors"] == 0
        )
    else:
        ok = (
            not facts["failed"]
            and 100 * facts["p95_us"] <= (100 + plan.limit) * facts["baseline_us"]
        )
    return "PASS" if ok else "BLOCK"


def verified(folder: Path, pin: str) -> Row:
    record = read(folder / "approval.json")
    report = read(folder / "receipt.json")
    policy = Limits.model_validate(record["criteria"]["plan"])
    if (
        record["format"] != policy.format
        or fingerprint(report) != pin
        or report["approval"] != fingerprint(record)
        or report["release"] != "UNDECIDED"
        or verdict(policy, report["facts"]["trace"]) != report["gate"]
    ):
        raise ValueError("Trace evidence changed")
    return record


def perform(
    plan: Path, folder: Path, approve: str | None, previous: Path | None, previous_sha: str | None
) -> Row:
    root = plan.parent
    if (
        plan.resolve(strict=True) != plan
        or folder.resolve() != folder
        or bool(previous) != bool(previous_sha)
    ):
        raise ValueError("Invalid trace scope")
    scope = Limits.model_validate(read(plan))
    reference = read(root / scope.reference)
    candidate = read(root / scope.candidate)
    if (root / scope.reference).samefile(root / scope.candidate):
        raise ValueError("Independent baseline required")
    criteria = dict(
        root=fingerprint(str(root)), plan=scope.model_dump(), reference=fingerprint(reference)
    )
    if previous and previous_sha and verified(previous, previous_sha)["criteria"] != criteria:
        raise ValueError("Changed trace criteria")
    binding = dict(
        format=scope.format, criteria=criteria, parent=previous_sha, subject=fingerprint(candidate)
    )
    digest = fingerprint(binding)
    if approve is None:
        return dict(status="PREVIEW", digest=digest, **binding)
    if approve != digest:
        raise ValueError("Trace changed")
    folder.mkdir(mode=0o700)
    write(folder / "approval.json", binding)
    try:
        facts = observe(scope, reference, candidate)
    except ValueError:
        facts = {"complete": False}
    report = dict(
        approval=digest, gate=verdict(scope, facts), release="UNDECIDED", facts=dict(trace=facts)
    )
    write(folder / "receipt.json", report)
    return dict(digest=fingerprint(report), **report)


def trace_plan(
    kind: str,
    limit: int,
    connection: Path | None = None,
    reference: str = "reference.json",
    candidate: str = "trace.json",
) -> None:
    """Draft queue (deadline ms), process (RSS bytes) or latency (max increase %) checks."""
    from .connection import operator

    try:
        root = operator(connection).bound_project()
        config = Limits.model_validate(
            dict(
                format="trace-check/1",
                kind=kind,
                reference=reference,
                candidate=candidate,
                limit=limit,
            )
        )
        write(root / "testos.json", config.model_dump())
        typer.echo(json.dumps(dict(status="DRAFT", execution="NOT_RUN", plan=config.model_dump())))
    except (OSError, ValueError, KeyError) as exc:
        raise typer.BadParameter("Review local scope, limit and existing plan") from exc
