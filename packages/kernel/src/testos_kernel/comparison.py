"""Conservative deterministic comparison. Metric deltas are not statistical conclusions."""

import json
import math
from typing import Any


def contract(spec: dict[str, Any]) -> str:
    return json.dumps(
        {k: v for k, v in spec.items() if k not in {"id", "created_at"}},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def assess_report(report: dict[str, Any], spec: dict[str, Any]) -> list[str]:
    run = report["run"]
    reasons = []
    if run["execution_status"] != "COMPLETED":
        reasons.append("execution_not_completed")
    if run["validity"] != "VALID":
        reasons.append("invalid_execution")
    if run["outcome"] not in {"PASS", "FAIL"}:
        reasons.append("outcome_not_assessed")
    if spec.get("kind") == "browser":
        expected = {i + 1 for i, s in enumerate(spec["steps"]) if s["type"] == "assert"}
        observed = report.get("checks", [])
        indices = [c["index"] for c in observed]
        # Execution stops at the first failure. Missing checks prohibit a passing gate,
        # but remain visible as NOT_RUN when comparing a valid failed execution.
        if run["outcome"] == "PASS" and (
            set(indices) != expected
            or len(indices) != len(expected)
            or not all(c["passed"] is True for c in observed)
        ):
            reasons.append("missing_or_inconsistent_checks")
        for c in observed:
            if c["index"] not in expected:
                reasons.append("unexpected_check")
        if run["outcome"] == "FAIL" and not any(c["passed"] is False for c in observed):
            reasons.append("missing_failure_evidence")
    elif not report.get("observations", {}):
        reasons.append("missing_measurements")
    lease = report.get("data_lease")
    if (spec.get("data_policy") or {}).get("mode") == "isolated_reference" and (
        not lease or lease["status"] != "CLEANED"
    ):
        reasons.append("data_cleanup_not_verified")
    return sorted(set(reasons))


def compare_reports(
    before: dict[str, Any],
    after: dict[str, Any],
    before_spec: dict[str, Any],
    after_spec: dict[str, Any],
) -> dict[str, Any]:
    warnings = []
    if contract(before_spec) != contract(after_spec):
        warnings.append("test_contract_changed")
    if before["run"]["environment"] != after["run"]["environment"]:
        warnings.append("environment_changed")
    for field in (
        "driver_id",
        "driver_version",
        "engine_version",
        "engine_fingerprint",
        "configuration_hash",
        "engine_configuration",
    ):
        a = (before["run"].get("execution_binding") or {}).get(field)
        b = (after["run"].get("execution_binding") or {}).get(field)
        if a != b:
            warnings.append("execution_binding_changed:" + field)
    if not before["run"].get("execution_binding") or not after["run"].get("execution_binding"):
        warnings.append("execution_binding_missing")
    warnings += ["baseline:" + r for r in assess_report(before, before_spec)]
    warnings += ["candidate:" + r for r in assess_report(after, after_spec)]
    checks = []
    old = {c["index"]: c for c in before.get("checks", [])}
    new = {c["index"]: c for c in after.get("checks", [])}
    planned = (
        {
            i + 1: step.get("assertion", {}).get("kind", "assert")
            for i, step in enumerate(after_spec.get("steps", []))
            if step.get("type") == "assert"
        }
        if after_spec.get("kind") == "browser"
        else {}
    )
    snapshot = (after.get("traceability") or {}).get("snapshot") or {}
    rules: dict[int, set[str]] = {}
    for case in snapshot.get("cases", []):
        for check in case.get("content", {}).get("checks", []):
            if check.get("kind") == "browser" and isinstance(check.get("step_index"), int):
                ref = check["requirement"]
                rules.setdefault(check["step_index"] + 1, set()).add(
                    f"{ref['id']}@{ref['version']} / {ref['criterion_id']}"
                )
    for index in sorted(set(old) | set(new) | set(planned)):
        a = old.get(index)
        b = new.get(index)
        status = (
            "NOT_RUN"
            if not a or not b
            else "REGRESSED"
            if a["passed"] and not b["passed"]
            else "RESOLVED"
            if not a["passed"] and b["passed"]
            else "UNCHANGED"
        )
        checks.append(
            {
                "index": index,
                "name": (b or a or {}).get("name", planned.get(index, "assert")),
                "rules": sorted(rules.get(index, set())),
                "before": a["passed"] if a else None,
                "after": b["passed"] if b else None,
                "status": status,
            }
        )
    metrics = []
    am = (before.get("observations") or {}).get("metrics", {})
    bm = (after.get("observations") or {}).get("metrics", {})
    for key in sorted(set(am) | set(bm)):
        a = am.get(key)
        b = bm.get(key)
        numeric = (
            isinstance(a, (int, float))
            and isinstance(b, (int, float))
            and math.isfinite(a)
            and math.isfinite(b)
        )
        metrics.append(
            {
                "name": key,
                "before": a,
                "after": b,
                "delta": b - a if numeric else None,
                "relative_change": (b - a) / abs(a) if numeric and a != 0 else None,
            }
        )
    gate = (
        "INCONCLUSIVE"
        if warnings
        else "PASS"
        if after["run"]["outcome"] == "PASS" and after["run"]["release_decision"] == "RELEASE"
        else "BLOCK"
    )
    return {
        "baseline_run_id": before["run"]["id"],
        "candidate_run_id": after["run"]["id"],
        "comparable": not warnings,
        "gate": gate,
        "warnings": sorted(set(warnings)),
        "checks": checks,
        "metrics": metrics,
        "limitations": [
            "Single-run metric deltas are descriptive, not statistical proof.",
            "Only linked, executed checks are covered. PASS does not establish overall quality.",
        ],
    }
