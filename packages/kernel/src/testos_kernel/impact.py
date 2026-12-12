"""Read-only impact projection. Never reuse a pass from a different commit or rule."""

from collections import Counter
from collections.abc import Callable
from typing import Any

from testos_contracts import RequirementInput, TestAsset, TestCaseInput

Record = dict[str, Any]


def evidence_gate(case: TestAsset, result: Record, head: str) -> str:
    report = result["report"]
    run = report["run"]
    execution = result["execution"]
    trace = report.get("traceability") or {}
    if (
        execution["commit_sha"] != head
        or execution["run_id"] != run["id"]
        or trace.get("run_id") != run["id"]
        or run["execution_status"] != "COMPLETED"
        or run["validity"] != "VALID"
    ):
        return "INCONCLUSIVE"
    linked = [
        r for r in trace["results"] if (r["case_id"], r["case_version"]) == (case.id, case.version)
    ]
    if run["outcome"] == "FAIL" or any(
        r["validity"] == "VALID" and r["outcome"] == "FAIL" for r in linked
    ):
        return "BLOCK"
    if result.get("deployment") == "MISMATCH":
        return "BLOCK"
    if result.get("deployment") != "VERIFIED":
        return "INCONCLUSIVE"
    expected = Counter(
        (
            c.requirement.id,
            c.requirement.version,
            c.requirement.criterion_id,
            c.metric,
            c.expression,
        )
        for c in TestCaseInput.model_validate(case.content).checks
    )
    observed = Counter(
        (
            r["requirement"]["id"],
            r["requirement"]["version"],
            r["requirement"]["criterion_id"],
            r["metric"],
            r["expression"],
        )
        for r in linked
        if r["validity"] == "VALID" and r["outcome"] == "PASS"
    )
    if (
        observed != expected
        or len(linked) != sum(expected.values())
        or not execution["baseline_run_id"]
        or run["outcome"] != "PASS"
        or not result["comparison"]["comparable"]
        or result["comparison"]["gate"] != "PASS"
    ):
        return "INCONCLUSIVE"
    return "PASS"


def impact(
    repository: str,
    head: str,
    paths: set[str],
    requirements: list[TestAsset],
    cases: list[TestAsset],
    regressions: list[Record],
    lookup: Callable[[str], Record | None],
) -> Record:
    current = {(r.id, r.version) for r in requirements if r.content["confirmed"]}
    versions = {(c.id, c.version) for c in cases}
    index: dict[tuple[str, int], list[Record]] = {}
    for row in regressions:
        snapshot = row["content"]["trace_snapshot"]
        if any((r["id"], r["version"]) not in current for r in snapshot["requirements"]):
            continue
        if any((c["id"], c["version"]) not in versions for c in snapshot["cases"]):
            continue
        for c in snapshot["cases"]:
            index.setdefault((c["id"], c["version"]), []).append(row)

    links: dict[tuple[str, int, str], list[TestAsset]] = {}
    for case in cases:
        for ref in {
            (x.requirement.id, x.requirement.version, x.requirement.criterion_id)
            for x in TestCaseInput.model_validate(case.content).checks
        }:
            links.setdefault(ref, []).append(case)
    unmapped = paths.copy()
    rules = []
    statuses = set()
    for asset in requirements:
        req = RequirementInput.model_validate(asset.content)
        scope = req.code_scope
        if not scope or scope.repository != repository:
            continue
        matches = sorted(
            f
            for f in paths
            if any(f.startswith(p) if p.endswith("/") else f == p for p in scope.paths)
        )
        if not matches:
            continue
        unmapped.difference_update(matches)
        for criterion in req.criteria:
            tests: list[Record] = []
            for case in links.get((asset.id, asset.version, criterion.id), []):
                rows = index.get((case.id, case.version), [])
                for reg in rows:
                    result = lookup(reg["id"])
                    tests.append(
                        {
                            "case": f"{case.id}@{case.version}",
                            "regression_id": reg["id"],
                            "title": reg["content"]["title"],
                            "run_id": result["execution"]["run_id"] if result else None,
                            "status": evidence_gate(case, result, head) if result else "NOT_RUN",
                            "deployment": result.get("deployment", "MISSING") if result else None,
                            "warnings": result["comparison"]["warnings"] if result else [],
                        }
                    )
                if not rows:
                    tests.append({"case": f"{case.id}@{case.version}", "status": "NO_REGRESSION"})
            states = {test["status"] for test in tests}
            status = (
                "NEEDS_REVIEW"
                if not req.confirmed
                else "NOT_DESIGNED"
                if not tests
                else next(
                    s
                    for s in ("BLOCK", "INCONCLUSIVE", "NO_REGRESSION", "NOT_RUN", "PASS")
                    if s in states
                )
            )
            statuses.add(status)
            rules.append(
                {
                    "id": f"{asset.id}@{asset.version}/{criterion.id}",
                    "title": req.title,
                    "criterion": criterion.description,
                    "source": req.source_ref,
                    "source_version": req.source_version,
                    "owner": asset.owner_principal_id,
                    "files": matches,
                    "tests": tests,
                    "status": status,
                }
            )
    gate = (
        "BLOCK"
        if "BLOCK" in statuses
        else ("PASS" if statuses == {"PASS"} and not unmapped else "INCONCLUSIVE")
    )
    return {"gate": gate, "rules": rules, "unmapped": sorted(unmapped)}
