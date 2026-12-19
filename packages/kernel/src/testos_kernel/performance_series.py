"""Compare ordered, non-overlapping performance runs with one frozen scope."""

import hashlib
import math
from datetime import datetime
from decimal import Decimal
from statistics import median
from typing import Any

from testos_contracts import PerformanceScenario

from .comparison import compare_reports, contract

Record = dict[str, Any]


def fingerprint(spec: Record) -> str:
    return hashlib.sha256(contract(spec).encode()).hexdigest()


def _values(rows: list[Record], metric: str) -> list[float | None]:
    values: list[float | None] = []
    for row in rows:
        value = ((row["report"].get("observations") or {}).get("metrics") or {}).get(metric)
        valid = (
            isinstance(value, (float, int))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value >= 0
            and (not metric.endswith(".rate") or value <= 1)
        )
        values.append(float(value) if valid and value is not None else None)
    return values


def _metric(rows: list[Record], name: str, limit: float, comparable: bool) -> Record:
    samples = _values(rows, name)
    relative = name.endswith(".p95")
    data: Record = dict(
        name=name,
        samples=samples,
        limit=limit,
        mode="relative" if relative else "absolute",
        before=None,
        after=None,
        change=None,
    )
    if not samples or any(v is None for v in samples) or len(samples) % 2:
        return dict(data, status="NOT_MEASURED")
    if not comparable:
        return dict(data, status="INCOMPARABLE")
    values = [Decimal(str(v)) for v in samples]
    a, b = median(values[::2]), median(values[1::2])
    data.update(before=float(a), after=float(b))
    if relative and not a and b:
        return dict(data, status="ZERO_BASELINE")
    change = (b - a) / a if relative and a else b - a
    if not math.isfinite(float(change)):
        return dict(data, status="INCOMPARABLE")
    return dict(
        data,
        change=float(change),
        status="REGRESSION" if change > Decimal(str(limit)) else "WITHIN_LIMIT",
    )


def compare_series(spec: Record, rows: list[Record], *, local_fixture: bool = False) -> Record:
    """Rows alternate baseline and candidate. The caller verifies version provenance."""
    plan = PerformanceScenario.model_validate(spec)
    count = plan.repetition.runs
    warnings: set[str] = set()
    if local_fixture and plan.environment != "local":
        warnings.add("wrong_fixture_environment")
    if count < 2 or len(rows) != 2 * count:
        warnings.add("incomplete_repetitions")
    expected = fingerprint(spec)
    versions: dict[str, str] = {}
    ids: set[str] = set()
    failures: list[str] = []
    runs = []
    end = None
    for i, row in enumerate(rows):
        role = ("baseline", "candidate")[i % 2]
        report = row["report"]
        run = report["run"]
        rid = run["id"]
        version = row["version"]
        if not rid or rid in ids:
            warnings.add("duplicate_or_missing_run")
        ids.add(rid)
        if not version or versions.setdefault(role, version) != version:
            warnings.add("version_changed")
        if row["deployment"] != ("LOCAL_FIXTURE" if local_fixture else "VERIFIED"):
            warnings.add("unverified_build:" + rid)
        if run.get("dataset_version") != rows[0]["report"]["run"].get("dataset_version"):
            warnings.add("dataset_changed:" + rid)
        if fingerprint(row["spec"]) != expected or run["environment"] != plan.environment:
            warnings.add("scope_changed:" + rid)
        binding = run.get("execution_binding") or {}
        original = rows[0]["report"]["run"].get("execution_binding") or {}
        if (
            not all(
                binding.get(k)
                for k in (
                    "driver_version",
                    "engine_version",
                    "engine_fingerprint",
                    "configuration_hash",
                    "node_id",
                )
            )
            or binding.get("driver_id") != plan.executor
        ):
            warnings.add("incomplete_binding:" + rid)
        if any(
            binding.get(k) != original.get(k)
            for k in ("node_id", "installation_id", "installation_revision")
        ):
            warnings.add("node_or_installation_changed:" + rid)
        try:
            start = datetime.fromisoformat(run["started_at"])
            finish = datetime.fromisoformat(run["finished_at"])
            if not start.tzinfo or not finish.tzinfo or start >= finish or (end and start < end):
                warnings.add("invalid_or_overlapping_interval:" + rid)
            end = finish
        except (KeyError, TypeError, ValueError):
            warnings.add("missing_interval:" + rid)
        comparison = compare_reports(rows[0]["report"], report, spec, row["spec"])
        warnings.update(rid + ":" + reason for reason in comparison["warnings"])
        if run["outcome"] == "FAIL" or run["release_decision"] == "BLOCK":
            if role == "baseline":
                warnings.add("baseline_failed:" + rid)
            else:
                failures.append(rid)
        elif run["release_decision"] != "RELEASE":
            warnings.add("undecided:" + rid)
        runs.append(
            dict(
                id=rid,
                role=role,
                version=version,
                deployment=row["deployment"],
                outcome=run["outcome"],
                validity=run["validity"],
                round=i // 2 + 1,
            )
        )
    if versions.get("baseline") == versions.get("candidate"):
        warnings.add("same_build")
    limits = plan.comparison.regression_thresholds
    if not all(math.isfinite(x) for x in (limits.p95_relative, limits.error_rate_absolute)):
        raise ValueError("Non-finite regression limits")
    names = {"http_req_duration.p95", "http_req_failed.rate"}
    for slo in plan.slo:
        if slo.expression.strip().startswith("p(95)"):
            names.add(slo.metric + ".p95")
        elif slo.expression.strip().startswith("rate") and (
            slo.metric.endswith("_failed") or slo.metric.startswith("operation_")
        ):
            names.add(slo.metric + ".rate")
    metrics = [
        _metric(
            rows,
            name,
            limits.p95_relative if name.endswith(".p95") else limits.error_rate_absolute,
            not warnings,
        )
        for name in sorted(names)
    ]
    regressions = []
    for m in metrics:
        if m["status"] == "REGRESSION":
            regressions.append(m["name"])
        elif m["status"] not in {"WITHIN_LIMIT", "INCOMPARABLE"}:
            warnings.add(m["status"].lower() + ":" + m["name"])
        elif m["status"] == "INCOMPARABLE" and not warnings:
            warnings.add("invalid_change:" + m["name"])
    gate = "INCONCLUSIVE" if warnings else "BLOCK" if failures or regressions else "PASS"
    return dict(
        gate=gate,
        comparable=not warnings,
        plan_hash=expected,
        rounds=count,
        versions=versions,
        runs=runs,
        metrics=metrics,
        regressions=regressions,
        failed_runs=failures,
        warnings=sorted(warnings),
        aggregation="median of run metrics; descriptive, not statistical significance",
    )
