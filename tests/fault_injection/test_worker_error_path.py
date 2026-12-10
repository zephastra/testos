import pytest

from testos_contracts import ExecutionStatus, PerformanceScenario, Run, RunObservations
from testos_driver_sdk import DriverContext, DriverRegistry
from testos_k6.plugin import K6Adapter, MANIFEST
from testos_evidence import FileSystemEvidenceStore
from testos_worker import RunService


def test_missing_authorization_marks_run_error(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("testos_storage.targets.LocalAuthorizationRegistry.get",lambda *args:None)
    scenario = PerformanceScenario.model_validate(
        {
            "id": "scenario-1",
            "target": "unknown",
            "environment": "test",
            "authorization": "missing",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "1s", "target": 1}],
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
        }
    )
    run = Run(
        id="run-1",
        scenario_id=scenario.id,
        scenario_version="v1",
        environment="test",
        executor_version="0.1.0",
        config_hash="hash",
        idempotency_key="key-1",
    )

    monkeypatch.setattr("testos_worker.service.get_run", lambda run_id: run)
    monkeypatch.setattr(
        "testos_worker.service.get_scenario",
        lambda scenario_id, tenant_id="default": scenario,
    )
    monkeypatch.setattr("testos_worker.service.update_run", lambda value: value)

    service = RunService(evidence_store=FileSystemEvidenceStore(tmp_path))
    with pytest.raises(PermissionError):
        service.execute(run.id)

    assert run.execution_status == ExecutionStatus.ERROR


def test_running_run_is_not_repeated(monkeypatch, tmp_path) -> None:
    scenario = PerformanceScenario.model_validate(
        {
            "id": "scenario-1",
            "target": "reference-target",
            "environment": "test",
            "authorization": "local-reference-target",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "1s", "target": 1}],
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
        }
    )
    run = Run(
        id="run-1",
        scenario_id=scenario.id,
        scenario_version="v1",
        environment="test",
        executor_version="0.1.0",
        config_hash="hash",
        idempotency_key="key-1",
        execution_status=ExecutionStatus.RUNNING,
    )

    monkeypatch.setattr("testos_worker.service.get_run", lambda run_id: run)
    monkeypatch.setattr(
        "testos_worker.service.get_scenario",
        lambda scenario_id, tenant_id="default": scenario,
    )
    monkeypatch.setattr("testos_worker.service.update_run", lambda value: value)

    service = RunService(evidence_store=FileSystemEvidenceStore(tmp_path))
    with pytest.raises(RuntimeError):
        service.execute(run.id)

    assert run.execution_status == ExecutionStatus.UNKNOWN


class _CleanupFailureDriver:
    name = "k6"
    version = "test"

    def capabilities(self) -> dict[str, object]:
        return {}

    def validate(self, scenario: PerformanceScenario) -> None:
        pass

    def prepare(self, context: DriverContext) -> None:
        context.workdir.mkdir(parents=True, exist_ok=True)

    def stimulate(self, context: DriverContext, scenario: PerformanceScenario) -> None:
        pass

    def observe(self, context: DriverContext, scenario: PerformanceScenario) -> RunObservations:
        return RunObservations(
            run_id=context.run_id,
            metrics={"http_req_failed.rate": 0.0},
            request_count=10,
            achieved_rps=10.0,
            generator_cpu_max=0.1,
            steady_state_seconds=1.0,
        )

    def health(self, context: DriverContext) -> dict[str, object]:
        return {"returncode": 0, "timed_out": False, "cancelled": False}

    def cleanup(self, context: DriverContext) -> None:
        raise RuntimeError("injected cleanup failure")


def test_cleanup_failure_invalidates_completed_run(monkeypatch, tmp_path) -> None:
    scenario = PerformanceScenario.model_validate(
        {
            "id": "scenario-1",
            "target": "reference-target",
            "environment": "test",
            "authorization": "local-reference-target",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "1s", "target": 1}],
            "measurement": {"min_samples": 1},
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
        }
    )
    run = Run(
        id="run-1",
        scenario_id=scenario.id,
        scenario_version="v1",
        environment="test",
        executor_version="0.1.0",
        config_hash="hash",
        idempotency_key="key-1",
    )
    monkeypatch.setattr("testos_worker.service.get_run", lambda run_id: run)
    monkeypatch.setattr(
        "testos_worker.service.get_scenario",
        lambda scenario_id, tenant_id="default": scenario,
    )
    monkeypatch.setattr("testos_worker.service.update_run", lambda value: value)
    monkeypatch.setenv("TESTOS_EVIDENCE_DIR", str(tmp_path))

    registry = DriverRegistry()
    registry.register(MANIFEST, lambda: K6Adapter(engine=_CleanupFailureDriver()))
    service = RunService(
        driver_registry=registry,
        evidence_store=FileSystemEvidenceStore(tmp_path),
    )
    service.execute(run.id)

    assert run.execution_status == ExecutionStatus.ERROR
    assert run.outcome.value == "NOT_ASSESSED"
    assert run.release_decision.value == "UNDECIDED"
    assert run.reasons == ["driver cleanup failed; run result is not trusted"]


def test_private_dns_answer_is_blocked_before_driver(monkeypatch, tmp_path) -> None:
    scenario = PerformanceScenario.model_validate(
        {
            "id": "scenario-1",
            "target": "reference-target",
            "environment": "test",
            "authorization": "local-reference-target",
            "target_url": "http://127.0.0.1:9001/work",
            "stages": [{"duration": "1s", "target": 1}],
            "slo": [{"metric": "http_req_failed", "expression": "rate<0.01"}],
        }
    )
    run = Run(
        id="run-dns",
        scenario_id=scenario.id,
        scenario_version="v1",
        environment="test",
        executor_version="0.1.0",
        config_hash="hash",
        idempotency_key="key-dns",
    )
    monkeypatch.setattr("testos_worker.service.get_run", lambda run_id: run)
    monkeypatch.setattr(
        "testos_worker.service.get_scenario",
        lambda scenario_id, tenant_id="default": scenario,
    )
    monkeypatch.setattr("testos_worker.service.update_run", lambda value: value)
    service = RunService(
        evidence_store=FileSystemEvidenceStore(tmp_path),
        address_resolver=lambda host, port: ["127.0.0.1", "10.0.0.5"],
    )
    with pytest.raises(PermissionError, match="10.0.0.5"):
        service.execute(run.id)
    assert run.execution_status == ExecutionStatus.ERROR
    assert run.release_decision.value == "UNDECIDED"
