import pytest
from testos_cli.verification import adapter_for
from testos_contracts.browser import BrowserScenario
from testos_contracts.enums import ExecutionStatus, Outcome, ReleaseDecision, Validity
from testos_contracts.run import Run
from testos_contracts.verification import VerificationResult


def test_browser_projection_preserves_native_verdict_and_omits_inputs() -> None:
    scenario = BrowserScenario(
        id="checkout",
        target="shop",
        target_url="https://example.org",
        authorization="private-scope",
        environment="lab",
        steps=[{"type": "assert", "assertion": {"kind": "visible"}}],
    )
    run = Run(
        id="r1",
        scenario_id="checkout",
        scenario_version="v1",
        environment="lab",
        executor_version="1",
        config_hash="digest",
        idempotency_key="key",
        execution_status=ExecutionStatus.COMPLETED,
        validity=Validity.VALID,
        outcome=Outcome.PASS,
    )
    view = VerificationResult.from_run(scenario, run)
    assert view.plan.methods == ("scenario",)
    assert view.plan.drivers == ("playwright",)
    assert "private-scope" not in view.model_dump_json()
    assert view.gate == "PASS" and run.release_decision == ReleaseDecision.UNDECIDED
    run.outcome = Outcome.FAIL
    assert VerificationResult.from_run(scenario, run).gate == "BLOCK"
    run.validity = Validity.INVALID
    assert VerificationResult.from_run(scenario, run).gate == "INCONCLUSIVE"
    run.validity = Validity.VALID
    run.execution_status = ExecutionStatus.ERROR
    run.outcome = Outcome.PASS
    assert VerificationResult.from_run(scenario, run).gate == "INCONCLUSIVE"
    run.scenario_id = "other"
    with pytest.raises(ValueError):
        VerificationResult.from_run(scenario, run)


def test_unknown_adapter_cannot_run() -> None:
    with pytest.raises(ValueError):
        adapter_for("unregistered/v1")
