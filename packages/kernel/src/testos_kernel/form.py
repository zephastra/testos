"""Evaluate independent UI, API and SQLite observations. No network or writes."""

import hashlib
import json
import re
from typing import Any

from testos_contracts.form import FormPlan, FormSequence

Row = dict[str, Any]


def expected_rows(plan: FormPlan, pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    current = dict(pairs)
    if len(current) != len(pairs) or current.get(plan.record) != plan.before:
        raise ValueError("The reviewed precondition is absent from this seed")
    if plan.operation == "delete":
        del current[plan.record]
    elif plan.after is not None:
        current[plan.record] = plan.after
    if len(current) > 10000:
        raise ValueError("Projected data exceeds the observation limit")
    return sorted(current.items())


def evaluate(scope: Row, evidence: Row) -> Row:
    """An unverified starting point forbids submitting. Recovery is an independent gate."""
    if scope.get("format") == "spa-edit/1":
        return evaluate_edit(scope, evidence)
    if scope.get("format") == "local-form/4":
        return evaluate_sequence(scope, evidence)
    checks: dict[str, str] = {}
    metric = scope["plan"]["metric"]

    def match(key: str, expected: object, observed: object) -> None:
        if type(expected) is not type(observed):
            checks[key] = "INCONCLUSIVE"
        else:
            checks[key] = "PASS" if expected == observed else "BLOCK"

    for phase in ("before", "after"):
        expected = scope[phase]
        actual = evidence.get(phase, {})
        for key in ("rows", "total", "keyed_sha"):
            match(phase + "." + key, expected[key], actual.get("database", {}).get(key))
        for source in ("ui", "api"):
            match(phase + "." + source, expected[metric], actual.get(source))
        if scope.get("format") == "local-form/3" or scope["plan"].get("journey"):
            match(phase + ".ui_link", True, actual.get("ui_link"))
            match(phase + ".result_page_link", True, actual.get("result_page_link"))
            match(phase + ".result_page", expected[metric], actual.get("result_page"))
        if "record" in scope:
            target = scope["plan"][phase]
            target_sha = hashlib.sha256(json.dumps(target).encode()).hexdigest()
            for layer in ("page_records", "api_records", "database_records"):
                observed = actual.get(layer)
                proof = observed if isinstance(observed, dict) else {}
                prefix = f"{phase}.{layer}."
                match(prefix + "rows", expected["rows"], proof.get("rows"))
                match(prefix + "keyed_sha", expected["keyed_sha"], proof.get("keyed_sha"))
                match(prefix + "present", target is not None, proof.get("present"))
                match(prefix + "target_sha", target_sha, proof.get("target_sha"))
        match(phase + ".read_only", True, actual.get("read_only"))
    ready = all(v == "PASS" for k, v in checks.items() if k.startswith("before."))
    if "control" in scope:
        match("control", scope["control"], evidence.get("control"))
    match("posts", 1, evidence.get("posts"))
    match("response", scope["plan"]["expected_status"], evidence.get("response"))
    if scope["plan"]["operation"] == "reject":
        # Reject even writes outside the selected projection when rejection means no changes.
        match("unchanged_image", True, evidence.get("unchanged_image"))
    client = scope.get("format") == "local-form/2" or (
        scope.get("format") == "local-form/3" and "client" in scope
    )
    details: Row = {}
    if client:
        request = evidence.get("request")
        attempts = evidence.get("attempts")
        if request not in ("MATCH", "MISMATCH", "REPEATED"):
            request = "UNCONFIRMED"
        details["request"] = request
        checks["request"] = "INCONCLUSIVE"
        if type(attempts) is int and attempts >= 0:
            details["attempts"] = attempts
            if attempts > 1 or request in ("MISMATCH", "REPEATED"):
                checks["request"] = "BLOCK"
            elif attempts == 1 and request == "MATCH":
                checks["request"] = "PASS"
    statuses = {v for k, v in checks.items() if not k.startswith("before.")}
    if "posts" not in evidence:
        business = "NOT_RUN"
    elif not ready:
        business = "INCONCLUSIVE" if evidence.get("posts") else "NOT_RUN"
    elif "BLOCK" in statuses:
        business = "BLOCK"
    elif "INCONCLUSIVE" in statuses:
        business = "INCONCLUSIVE"
    else:
        business = "PASS"
    gate = business
    if business != "BLOCK" and (
        evidence.get("recovery") not in ("RESTORED", "UNCHANGED")
        or evidence.get("gaps") != []
        or business == "NOT_RUN"
    ):
        gate = "INCONCLUSIVE"
    if ready and checks.get("request") == "BLOCK":
        # The submitted intent is faulty even though the adapter was never allowed to write.
        gate = "BLOCK"
    return dict(
        ready=ready, checks=checks, business=business, gate=gate, release="UNDECIDED", **details
    )


def evaluate_edit(scope: Row, evidence: Row) -> Row:
    """Re-evaluate independent projections without a running app or model."""
    from testos_contracts.spa import SpaEdit

    from .browser_case import sha

    plan = SpaEdit.model_validate_json(json.dumps(scope["plan"]))
    checks: dict[str, str] = {}
    for i, phase in enumerate(("before", "after")):
        values = plan.before if not i else plan.before | plan.changes
        expected = {"ui": sha(values), "api": sha(values), "database": sha(values)}
        expected.update({"db." + k: v[i] for k, v in plan.projections.items()})
        observed = evidence.get(phase, {})
        for name, pin in expected.items():
            value = observed.get(name)
            checks[phase + "." + name] = (
                "INCONCLUSIVE"
                if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value)
                else "PASS"
                if value == pin
                else "BLOCK"
            )
    ready = all(v == "PASS" for k, v in checks.items() if k.startswith("before."))
    expected_request = dict(
        method=plan.method, route=sha(plan.endpoint), body=sha(plan.changes), status=plan.status
    )
    actual = evidence.get("writes")
    checks["request"] = (
        "PASS" if actual == [expected_request] else "BLOCK" if actual else "INCONCLUSIVE"
    )
    checks["scope"] = "PASS" if evidence.get("denied") == [] else "INCONCLUSIVE"
    trace = evidence.get("requests", [])
    suppressed = evidence.get("suppressed", [])
    allowed_skips = {sha(path) for path in plan.suppress}
    skipped = [item for item in trace if item.get("route") in allowed_skips]
    mutations = [item for item in trace if item.get("method") != "GET" and item not in skipped]
    refresh = dict(method="POST", route=sha(plan.refresh))
    observed_writes = [item for item in mutations if item != refresh]
    page = dict(method="GET", route=sha(plan.page))
    readback = dict(method="GET", route=sha(plan.endpoint))
    write = dict(method=plan.method, route=sha(plan.endpoint))
    # A second read from the first page does not prove a fresh observation after the edit.
    split = trace.index(write) if write in trace else len(trace)

    def reopened(items: list[Row]) -> bool:
        return (
            items.count(page) == 1
            and readback in items
            and items.index(page) < items.index(readback)
        )

    complete = (
        0 < len(trace) <= 450
        and skipped == suppressed
        and "suppressed" in evidence
        and reopened(trace[:split])
        and reopened(trace[split + 1 :])
        and mutations.count(refresh) == evidence.get("refreshes")
        and mutations.count(refresh) <= (4 if plan.refresh else 0)
        and observed_writes == [write]
    )
    checks["trace"] = "PASS" if complete else "INCONCLUSIVE"
    checks["controls"] = (
        "PASS" if evidence.get("selection") == sha(scope["choice"]) else "INCONCLUSIVE"
    )
    checks["recovery"] = (
        "PASS"
        if evidence.get("recovery") == "RESTORED" and evidence.get("restored") == scope["seed"]
        else "INCONCLUSIVE"
    )
    checks["complete"] = "PASS" if evidence.get("gaps") == [] else "INCONCLUSIVE"
    business = (
        "NOT_RUN"
        if not actual
        else (
            "INCONCLUSIVE"
            if not ready
            else "BLOCK"
            if "BLOCK" in checks.values()
            else "PASS"
            if set(checks.values()) == {"PASS"}
            else "INCONCLUSIVE"
        )
    )
    return dict(
        ready=ready,
        checks=checks,
        business=business,
        gate="INCONCLUSIVE" if business == "NOT_RUN" else business,
        release="UNDECIDED",
    )


def evaluate_sequence(scope: Row, evidence: Row) -> Row:
    # Each action has independent before and after checks. Only the owner can restore.
    sequence = FormSequence.model_validate(scope["plan"])
    runs = evidence.get("steps", [])
    scopes = scope["steps"]
    if (
        not isinstance(runs, list)
        or len(runs) > len(sequence.steps)
        or len(scopes) != len(sequence.steps)
    ):
        raise ValueError("Unexpected sequence evidence")
    checks: dict[str, str] = {}
    steps: list[Row] = []
    gate = "PASS"
    for i, step in enumerate(sequence.steps):
        bound = scopes[i]
        if (
            bound["plan"] != step.model_dump()
            or bound.get("record")
            != (sequence.expectations.binding(i) if sequence.expectations else None)
            or bound.get("control") != (sequence.controls[i] if sequence.controls else None)
            or bound.get("format") != "local-form/3"
            or ("client" in bound)
            or (i and bound["before"] != scopes[i - 1]["after"])
            or (not i and bound["before"] != scope["before"])
            or (i + 1 == len(scopes) and bound["after"] != scope["after"])
            or bound["after"]["total"] - bound["before"]["total"]
            != (step.after or 0) - (step.before or 0)
            or bound["after"]["rows"] - bound["before"]["rows"]
            != int(step.before is None) - int(step.after is None)
        ):
            raise ValueError("Sequence scope changed")
        record = runs[i] if i < len(runs) else {}
        verdict = evaluate(bound, record)
        state = verdict["business"]
        if state == "PASS" and (
            not all(
                isinstance(record.get(k), str) and re.fullmatch("[a-f0-9]{64}", record[k])
                for k in ("starting_image", "submitted_image")
            )
            or (i and record["starting_image"] != runs[i - 1].get("submitted_image"))
        ):
            state = "INCONCLUSIVE"
        if state == "BLOCK":
            gate = "BLOCK"
        elif gate == "PASS" and (state != "PASS" or record.get("gaps") != []):
            gate = "INCONCLUSIVE"
        if gate != "PASS" and i + 1 < len(runs):
            raise ValueError("Unexpected continuation")
        checks.update({f"{i + 1}.{k}": v for k, v in verdict["checks"].items()})
        summary: Row = dict(operation=step.operation, business=state)
        if sequence.expectations:
            summary["slot"] = sequence.expectations.steps[i].slot
        steps.append(summary)
    business = gate
    if gate == "PASS" and (
        evidence.get("gaps") != [] or evidence.get("recovery") not in ("RESTORED", "UNCHANGED")
    ):
        gate = "INCONCLUSIVE"
    return dict(gate=gate, business=business, checks=checks, steps=steps, release="UNDECIDED")
