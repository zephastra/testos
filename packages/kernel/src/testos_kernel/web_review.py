"""Evaluate only predeclared UI expectations. No access to browser text or credentials."""

from typing import Any

from testos_contracts.web_check import WebPlan

from .ui_review import RULES

Row = dict[str, Any]
RULESET = "web-review/1"


def evaluate(plan: WebPlan, report: Row) -> Row:
    nodes = report["pages"]
    findings = []
    checks = report["checks"]
    actions = report["interactions"]
    outcomes = []
    incomplete = bool(
        report["stop"]
        or report["gaps"]
        or report["incidents"]
        or len(nodes) != len(plan.views)
        or len(checks) != len(plan.checks)
        or len(actions) != len(plan.interactions)
        or report["login"] != ("CONFIRMED" if plan.login else "NONE")
    )
    total_controls = 0
    for i, (page, view) in enumerate(zip(nodes, plan.views, strict=False), 1):
        if page.get("page") != i or page["state"] != "LOADED":
            incomplete = True
            continue
        total_controls += len(page["controls"])
        metrics = page["metrics"]
        for name, rule in (
            ("overflow_px", "UI-008"),
            ("covered_centers", "UI-005"),
            ("broken_images", "UI-011"),
        ):
            if metrics[name]:
                findings.append(dict(page=i, rule=rule, label=RULES[rule], count=metrics[name]))
        if [e["id"] for e in page["exercises"]] != view.exercises:
            incomplete = True
        for item in page["exercises"]:
            outcomes.append(
                dict(kind="exercise", page=i, index=item["id"], matched=item["matched"])
            )
    for kind, items in (("interaction", actions), ("readback", checks)):
        outcomes.extend(dict(kind=kind, index=i, matched=value) for i, value in enumerate(items, 1))
    if plan.trial:
        if (
            report["trial"] == "OBSERVED"
            and report["recovery"] == "ABSENCE_OBSERVED"
            and all(200 <= report["posts"].get(k, 0) < 400 for k in ("create", "remove"))
        ):
            outcomes.append(dict(kind="disposable_record", index=1, matched=True))
        else:
            incomplete = True
    planned = (
        len(plan.checks)
        + len(plan.interactions)
        + sum(len(v.exercises) for v in plan.views)
        + int(bool(plan.trial))
    )
    if len(outcomes) != planned or any(type(item["matched"]) is not bool for item in outcomes):
        incomplete = True
    failures = [item for item in outcomes if item["matched"] is False]
    if incomplete or not planned:
        gate = "INCONCLUSIVE"
    elif failures:
        gate = "BLOCK"
    else:
        gate = "INCONCLUSIVE" if findings else "PASS"
    return dict(
        rules=RULESET,
        gate=gate,
        release="UNDECIDED",
        findings=findings,
        registered_pages=len(plan.views),
        loaded_pages=sum(n["state"] == "LOADED" for n in nodes),
        observed_controls=total_controls,
        planned=planned,
        matched=sum(item["matched"] is True for item in outcomes),
        failed=failures,
        unverified=max(0, planned - len(outcomes)),
        evidence_complete=not incomplete,
        scope="reviewed_ui_expectations_only",
    )
