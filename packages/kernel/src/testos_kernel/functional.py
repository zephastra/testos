"""Deterministic functional-test decisions, independent of GUI drivers."""

from testos_contracts.enums import Outcome, ReleaseDecision, Validity

from .verdict import VerdictDecision


def decide_functional(
    *,
    assertions: int,
    failed: bool,
    execution_error: str | None = None,
) -> VerdictDecision:
    if execution_error or assertions == 0:
        return VerdictDecision(
            Validity.INVALID,
            Outcome.NOT_ASSESSED,
            ReleaseDecision.UNDECIDED,
            (execution_error or "no assertions executed",),
        )
    if failed:
        return VerdictDecision(
            Validity.VALID,
            Outcome.FAIL,
            ReleaseDecision.BLOCK,
            ("assertion failed",),
        )
    return VerdictDecision(
        Validity.VALID,
        Outcome.PASS,
        ReleaseDecision.RELEASE,
        ("all assertions satisfied",),
    )
