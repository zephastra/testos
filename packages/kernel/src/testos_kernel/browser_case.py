"""Recompute business checks independently from the browser's transport status."""

import hashlib
import json
import re
from typing import Any

from testos_contracts.browser_case import MAX_ID, BrowserRule, TextDraft, TextForm

Row = dict[str, Any]


def sha(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def evaluate(scope: Row, evidence: Row) -> Row:
    rule = BrowserRule.model_validate(scope["rule"])
    checks: dict[str, str] = {}

    def match(label: str, value: object, expected: object) -> None:
        if type(value) is not type(expected):
            checks[label] = "INCONCLUSIVE"
        else:
            checks[label] = "PASS" if value == expected else "BLOCK"

    def present(label: str, valid: bool) -> None:
        checks[label] = "PASS" if valid else "INCONCLUSIVE"

    before = scope["baseline"]
    present(
        "approved_baseline",
        type(before.get("count")) is int
        and before["count"] > 0
        and bool(re.fullmatch("[a-f0-9]{64}", before.get("sha", ""))),
    )
    match("baseline", evidence.get("before"), before)
    proposed = None
    if "assisted" in scope:
        proposed = TextDraft.model_validate(scope["assisted"]["draft"]).resolve(
            rule, {k: TextForm.model_validate(v) for k, v in scope["forms"].items()}
        )
    operations = list(proposed) if proposed else rule.operations()
    steps = evidence.get("steps", [])
    present("all_operations", len(steps) == len(operations))
    key = steps[0].get("id") if steps else None
    present("assigned_id", type(key) is int and 0 < key <= MAX_ID and key != rule.sample)
    requests = evidence.get("requests", [])
    expected_requests = [dict(method="GET", route=sha(rule.entry), status=200)]
    via = scope.get("via", [])
    if len(set(via)) != len(via) or not set(via) <= set(rule.via):
        raise ValueError("Unapproved intermediate route")
    expected_requests.extend(dict(method="GET", route=sha(path), status=200) for path in via)
    if checks["assigned_id"] == "PASS" and type(key) is int:
        for op, step in zip(operations, steps, strict=False):
            page = rule.path("create" if op == "create" else "update", key)
            expected_requests.extend(
                [
                    dict(method="GET", route=sha(page), status=200),
                    dict(method="POST", route=sha(rule.path(op, key)), status=step.get("status")),
                    dict(method="GET", route=sha(rule.entry), status=200),
                ]
            )
    present("request_trace", requests == expected_requests)
    for op, row in zip(operations, steps, strict=False):
        shape = TextForm.model_validate(scope["forms"][op])
        values = proposed[op] if proposed else shape.values(rule, op)
        prefix = op + "."
        match(prefix + "operation", row.get("operation"), op)
        match(prefix + "submitted", row.get("body"), sha(values))
        match(prefix + "form", row.get("form"), sha(scope["forms"][op]))
        present(
            prefix + "response",
            type(row.get("status")) is int and row["status"] in (200, 201, 204, 302, 303),
        )
        match(prefix + "key", row.get("id"), key)
        match(prefix + "total", row.get("count"), before["count"] + (op != "delete"))
        match(prefix + "other_rows", row.get("others"), before["sha"])
        match(prefix + "saved_text", row.get("target"), sha(values if op != "delete" else None))
        match(prefix + "visible_result", row.get("ui"), True)
    present("read_only", evidence.get("unchanged") is True)
    present("cleanup", evidence.get("recovery") in ("RESTORED", "UNCHANGED"))
    present("complete", evidence.get("gaps") == [])
    gate = (
        "BLOCK"
        if "BLOCK" in checks.values()
        else ("INCONCLUSIVE" if "INCONCLUSIVE" in checks.values() else "PASS")
    )
    return dict(gate=gate, release="UNDECIDED", checks=checks)
