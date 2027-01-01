"""Evaluate negative controls independently from the successful CRUD lifecycle."""

from typing import Any

from . import web_flow

Row = dict[str, Any]


def compare(prior: Row, record: Row) -> str:
    """A changed engine can reproduce a symptom but cannot establish a same-engine fix."""
    gate = verdict(record)
    if gate == "INCONCLUSIVE" or record["cleanup"] != "ABSENCE_VERIFIED":
        return "REVIEW"
    if gate == "PASS":
        return "NOT_REPRODUCED" if record["engine"] == prior["engine"] else "NEW_BASELINE"
    if (
        prior["failure"] == record["stop"]
        and prior["stage"] == record["stage"]
        and prior["prefix"] == record.get("confirmed_prefix", {}).get("length")
        and record["stop"] in ("field_mismatch", "unexpected_overwrite", "delete_not_reflected")
    ):
        return "REPRODUCED"
    return "DIFFERENT_FAILURE"


def result(case: Row) -> str:
    kind = case["kind"]
    if case.get("changed"):
        return "BLOCK"
    if case.get("success"):
        return "INCONCLUSIVE"
    if case.get("unchanged") is not True or case.get("complete") is not True:
        return "INCONCLUSIVE"
    sent = case.get("forwarded")
    if kind in ("empty", "spaces"):
        if sent == 0 and case.get("attempts") == 0 and case.get("feedback"):
            return "PASS"
    elif kind == "duplicate":
        if sent == 0 and case.get("attempts") == 0 and case.get("feedback"):
            return "PASS"
        if (
            sent == 1
            and case.get("attempts") == 1
            and case.get("status") in (200, 400, 409, 422)
            and case.get("ack") is False
            and case.get("reason_confirmed")
        ):
            return "PASS"
    elif (
        kind == "failed_update"
        and sent == 0
        and case.get("attempts") == 1
        and case.get("simulated") is True
        and case.get("status") == 503
    ):
        return "PASS"
    return "INCONCLUSIVE"


def verdict(record: Row) -> str:
    regular = web_flow.verdict(record)
    cases = record["cases"]
    if regular == "BLOCK" or any(result(row) == "BLOCK" for row in cases):
        return "BLOCK"
    if (
        regular == "PASS"
        and [r["kind"] for r in cases] == ["empty", "spaces", "duplicate", "failed_update"]
        and all(result(row) == "PASS" for row in cases)
    ):
        return "PASS"
    return "INCONCLUSIVE"
