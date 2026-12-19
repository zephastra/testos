import hashlib
import json
import logging
import os
import socket
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from urllib.parse import urlsplit

from testos_contracts import (
    BrowserScenario,
    ExecutionRequest,
    ExecutionStatus,
    Outcome,
    PerformanceScenario,
    ReleaseDecision,
    Run,
    Validity,
)
from testos_contracts.verification import VerificationResult
from testos_driver_sdk import DriverContext, DriverRegistry, discover_drivers
from testos_evidence import FileSystemEvidenceStore
from testos_policy import EgressPolicy, SchedulerQuotas, validate_target_authorization
from testos_storage import get_run, get_scenario, update_run
from testos_storage.drivers import claim_bound_run, get_driver_settings
from testos_storage.traceability import get_run_trace, save_trace_results

from .authorizations import LocalAuthorizationRegistry
from .bindings import bind_test_inputs
from .evaluation import EvaluationRegistry, discover_evaluators

logger = logging.getLogger(__name__)


def resolve_host_addresses(host: str, port: int) -> list[str]:
    return sorted(
        {str(record[4][0]) for record in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    )


class RunService:
    def __init__(
        self,
        driver_registry: DriverRegistry | None = None,
        authorization_registry: LocalAuthorizationRegistry | None = None,
        evidence_store: FileSystemEvidenceStore | None = None,
        scheduler: SchedulerQuotas | None = None,
        address_resolver: Callable[[str, int], list[str]] | None = None,
        evaluators: EvaluationRegistry | None = None,
        node_id: str | None = None,
    ) -> None:
        self.drivers = driver_registry or discover_drivers()
        self.authorizations = authorization_registry or LocalAuthorizationRegistry()
        self.evidence = evidence_store or FileSystemEvidenceStore(
            os.getenv("TESTOS_EVIDENCE_DIR", "artifacts")
        )
        self.scheduler = scheduler
        self.resolve_addresses = address_resolver or resolve_host_addresses
        self.evaluators = evaluators or discover_evaluators()
        self.node_id = node_id or os.getenv("TESTOS_NODE_ID") or "local-worker"

    def execute(self, run_id: str) -> Run:
        run = get_run(run_id)
        if run is None:
            raise KeyError(f"run not found: {run_id}")
        scenario = get_scenario(run.scenario_id, run.tenant_id)
        if scenario is None:
            self._error(run, f"scenario not found: {run.scenario_id}")
            update_run(run)
            raise KeyError(run.reasons[0])
        if run.execution_binding and run.execution_binding.node_id != self.node_id:
            raise PermissionError("run is pinned to a different execution node")
        if run.execution_status != ExecutionStatus.PENDING:
            # Bound runs are reconciled under an exclusive node lease on restart.
            if run.execution_status == ExecutionStatus.RUNNING and not run.execution_binding:
                run.execution_status = ExecutionStatus.UNKNOWN
                run.validity = Validity.INVALID
                run.outcome = Outcome.NOT_ASSESSED
                run.release_decision = ReleaseDecision.UNDECIDED
                run.reasons = [
                    "previous execution state is unknown; refusing to repeat external side effects"
                ]
                run.finished_at = datetime.now(UTC)
                update_run(run)
            if run.execution_binding and run.execution_status == ExecutionStatus.RUNNING:
                return run
            raise RuntimeError(f"run is not pending: {run.id} ({run.execution_status.value})")
        driver = None
        context = None
        result = None
        trace = None
        admitted = False
        caught = None
        artifacts = []
        observations = None
        data_lifecycle = None
        fixture_requested = False
        authorize_url = None
        try:
            trace = (
                get_run_trace(run.tenant_id, run.id)
                if getattr(scenario, "test_cases", None)
                else None
            )
            if getattr(scenario, "test_cases", None) and trace is None:
                raise ValueError("linked test cases require a frozen run trace")
            if isinstance(scenario, PerformanceScenario) and scenario.test_cases:
                if trace is None:
                    raise ValueError("linked test cases require a frozen run trace")
                scenario = bind_test_inputs(scenario, trace["snapshot"])
            driver = self.drivers.create(
                scenario.executor,
                run.execution_binding.engine_configuration if run.execution_binding else None,
            )
            request = ExecutionRequest(
                kind=scenario.model_dump(mode="json")["kind"], spec=scenario.model_dump(mode="json")
            )
            if request.kind not in driver.manifest.kinds:
                raise ValueError("driver does not support this scenario kind")
            resources = driver.validate(request)
            probe = None
            if run.execution_binding:
                binding = run.execution_binding
                if (
                    binding.driver_id != driver.manifest.id
                    or binding.driver_version != driver.manifest.version
                ):
                    raise RuntimeError("pinned driver version changed; resubmit after review")
                digest = hashlib.sha256(
                    binding.configuration.model_dump_json().encode()
                ).hexdigest()
                if digest != binding.configuration_hash:
                    raise RuntimeError("pinned driver configuration hash is invalid")
                settings = get_driver_settings(run.tenant_id, binding.driver_id)
                if not settings.enabled:
                    raise PermissionError("driver is disabled for new executions")
                for limits in (binding.configuration.limits, settings.limits):
                    if (
                        resources.duration_seconds > limits.max_duration_seconds
                        or resources.concurrency > limits.max_concurrency
                    ):
                        raise PermissionError("scenario exceeds configured driver resource limits")
                probe = driver.probe()
                if (
                    not probe.available
                    or probe.version != binding.engine_version
                    or probe.fingerprint != binding.engine_fingerprint
                ):
                    raise RuntimeError(
                        "pinned engine is unavailable or changed; resubmit after review"
                    )
            authorization = self.authorizations.get(scenario.authorization, run.tenant_id)
            if authorization is None:
                raise PermissionError(f"unknown target authorization: {scenario.authorization}")
            egress = EgressPolicy(
                allowed_hosts={authorization.host},
                allowed_ports=set(authorization.ports),
                allowed_schemes=set(authorization.schemes),
                allowed_path_prefixes=set(authorization.path_prefixes),
                allow_loopback=authorization.host in {"127.0.0.1", "localhost"},
                allow_private_networks=authorization.proof_type
                in {"compose-development", "user-authorized-test"},
            )

            authorized_target = scenario.target

            def authorize_url(url: str) -> None:
                reasons = validate_target_authorization(
                    authorization,
                    target=authorized_target,
                    url=url,
                    requested_rate=resources.rate,
                    requested_concurrency=resources.concurrency,
                    requested_duration_seconds=resources.duration_seconds,
                    now=datetime.now(UTC),
                )
                reason = egress.validate_url(url)
                if reason:
                    reasons.append(reason)
                parsed = urlsplit(url)
                if not reasons:
                    reasons.extend(
                        egress.validate_resolved_addresses(
                            self.resolve_addresses(
                                parsed.hostname or "",
                                parsed.port or (443 if parsed.scheme == "https" else 80),
                            )
                        )
                    )
                if reasons:
                    raise PermissionError("; ".join(reasons))

            authorize_url(str(scenario.target_url))
            if self.scheduler is not None:
                admission = self.scheduler.admit(
                    run_id=run.id,
                    tenant_id=run.tenant_id,
                    principal_id=run.created_by,
                    duration_seconds=resources.duration_seconds,
                    virtual_users=resources.concurrency,
                    estimated_cost=getattr(getattr(scenario, "policy", None), "max_cost", 0.0),
                )
                admission.require_allowed()
                admitted = True
            if run.execution_binding:
                claimed = claim_bound_run(run.tenant_id, run.id, run.execution_binding)
                if claimed != "CLAIMED":
                    return get_run(run.id) or run
            run.execution_status = ExecutionStatus.RUNNING
            run.started_at = datetime.now(UTC)
            update_run(run)
            execution_authorizer = authorize_url
            if (
                isinstance(scenario, BrowserScenario)
                and scenario.data_policy
                and scenario.data_policy.mode == "isolated_reference"
            ):
                from .fixtures import prepare_data

                fixture_requested = True
                scenario, data_lifecycle = prepare_data(run, scenario, self.node_id, authorize_url)
                request = ExecutionRequest(kind="browser", spec=scenario.model_dump(mode="json"))
                namespace_path = "/sandbox/" + run.id + "/"

                def isolated_authorizer(url: str) -> None:
                    authorize_url(url)
                    if not urlsplit(url).path.startswith(namespace_path):
                        raise PermissionError("隔离测试请求离开本次运行的命名空间")

                execution_authorizer = isolated_authorizer
            context = DriverContext(
                run_id=run.id,
                workdir=self.evidence.root / run.id,
                deadline=datetime.now(UTC) + timedelta(seconds=resources.duration_seconds + 30),
                cancel_event=Event(),
                authorize_url=execution_authorizer,
                metadata={"node_id": self.node_id, "driver_version": driver.manifest.version},
            )
            driver.prepare(context)
            result = driver.execute(context, request)
            if result.error:
                raise RuntimeError(result.error)
            evaluation = self.evaluators.evaluate(scenario, result, trace)
            if trace:
                save_trace_results(run.tenant_id, run.id, evaluation.linked_results)
                trace["results"] = evaluation.linked_results
            verdict = evaluation.verdict
            observations = evaluation.observations
            run.execution_status = ExecutionStatus.COMPLETED
            run.validity = verdict.validity
            run.outcome = verdict.outcome
            run.release_decision = verdict.release_decision
            run.reasons = list(verdict.reasons)
            if (
                trace
                and run.outcome == Outcome.PASS
                and (
                    trace["snapshot"].get("review_reasons")
                    or any(
                        not req["content"]["confirmed"] for req in trace["snapshot"]["requirements"]
                    )
                )
            ):
                run.release_decision = ReleaseDecision.UNDECIDED
                run.reasons.extend(
                    trace["snapshot"].get("review_reasons")
                    or ["linked requirements need human confirmation"]
                )
        except Exception as exc:
            caught = exc
            self._error(run, str(exc))
        finally:
            if driver is not None and context is not None:
                try:
                    driver.cleanup(context)
                except Exception:
                    logger.exception("driver cleanup failed for run %s", run.id)
                    self._error(run, "driver cleanup failed; run result is not trusted")
            if fixture_requested:
                from .fixtures import cleanup_data

                try:
                    data_lifecycle = cleanup_data(
                        run.tenant_id, run.id, self.node_id, authorize_url
                    )
                except Exception:
                    data_lifecycle = {**(data_lifecycle or {}), "cleanup_status": "FAILED"}
                    self._error(run, "隔离数据清理或验证失败，测试结果不能作为发布依据")
            if admitted and self.scheduler is not None:
                self.scheduler.release(
                    run.id, actual_cost=getattr(getattr(scenario, "policy", None), "max_cost", 0.0)
                )
            if run.execution_status != ExecutionStatus.PENDING:
                run.finished_at = datetime.now(UTC)
                try:
                    if result is not None and context is not None:
                        for item in result.artifacts:
                            path = Path(item.path).resolve()
                            root = context.workdir.resolve()
                            if not path.is_relative_to(root):
                                raise ValueError("driver artifact escapes run work directory")
                            name = path.relative_to(root).as_posix().replace("/", "__")
                            artifact = (
                                self.evidence.write_text(
                                    run.id,
                                    name,
                                    path.read_text(encoding="utf-8", errors="replace"),
                                    kind=item.kind,
                                    redact=item.redact,
                                )
                                if item.text
                                else self.evidence.write_bytes(
                                    run.id, name, path.read_bytes(), kind=item.kind
                                )
                            )
                            artifacts.append(artifact.model_dump(mode="json"))
                    report = {
                        "run_id": run.id,
                        "scenario_id": scenario.id,
                        "config_hash": run.config_hash,
                        "validity": run.validity.value,
                        "outcome": run.outcome.value,
                        "release_decision": run.release_decision.value,
                        "reasons": run.reasons,
                        "observations": observations,
                        "traceability": trace,
                        "execution_binding": run.execution_binding.model_dump(mode="json")
                        if run.execution_binding
                        else None,
                        "checks": [c.model_dump(mode="json") for c in result.checks]
                        if result
                        else [],
                        "details": {
                            **(result.details if result else {}),
                            "data_lifecycle": data_lifecycle,
                            "verification": VerificationResult.from_run(scenario, run).model_dump(
                                mode="json"
                            ),
                        },
                        "artifacts": artifacts,
                    }
                    report_artifact = self.evidence.write_text(
                        run.id,
                        "report.json",
                        json.dumps(report, ensure_ascii=False, indent=2),
                        kind="report",
                        redact=False,
                    )
                    run.evidence_refs = [a["path"] for a in artifacts] + [report_artifact.path]
                except Exception as exc:
                    self._error(run, f"evidence persistence failed: {type(exc).__name__}")
                    caught = caught or exc
                update_run(run)
        if caught:
            raise caught
        return run

    @staticmethod
    def _error(run: Run, reason: str) -> None:
        run.execution_status = ExecutionStatus.ERROR
        run.validity = Validity.INVALID
        run.outcome = Outcome.NOT_ASSESSED
        run.release_decision = ReleaseDecision.UNDECIDED
        run.reasons = [reason]
        run.finished_at = datetime.now(UTC)
