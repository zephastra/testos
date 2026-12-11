import subprocess

from testos_contracts import (
    DriverArtifact,
    DriverManifest,
    DriverResult,
    EngineProbe,
    ExecutionRequest,
    ExecutionResources,
    PerformanceScenario,
)
from testos_driver_sdk import DriverContext, DriverRegistration
from testos_driver_sdk.probes import probe_executable

from .driver import K6Driver
from .operations import operation_urls, operations_for

MANIFEST = DriverManifest(
    id="k6",
    name="k6 HTTP 性能测试",
    version="0.3.0",
    engine="Grafana k6",
    kinds=["performance"],
    platforms=["windows", "linux", "darwin"],
    capabilities={
        "cancellable": True,
        "distributed": False,
        "screenshots": False,
        "metrics": True,
        "requires_target_authorization": True,
    },
    scenario_schema=PerformanceScenario.model_json_schema(),
)


class K6Adapter:
    manifest = MANIFEST

    def __init__(self, engine: K6Driver | None = None) -> None:
        self.engine = engine or K6Driver()

    def configure(self, configuration: dict[str, str]) -> None:
        if set(configuration) - {"executable_path"}:
            raise ValueError("unsupported engine configuration")
        if configuration.get("executable_path"):
            self.engine.runner.binary = configuration["executable_path"]

    def probe(self) -> EngineProbe:
        return probe_executable(self.engine.runner.binary or "k6", ["version"])

    def self_test(self) -> EngineProbe:
        probe = self.probe()
        if not probe.available or not probe.executable:
            return probe
        try:
            subprocess.run(
                [probe.executable, "run", "--vus", "1", "--iterations", "1", "-"],
                input=(
                    "export default function () { if (1 + 1 !== 2) throw new Error('self test'); }"
                ),
                text=True,
                capture_output=True,
                timeout=20,
                check=True,
            )
            return probe.model_copy(
                update={"reason": "engine executed a local script; no target traffic"}
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return probe.model_copy(
                update={"available": False, "reason": f"self-test failed: {type(exc).__name__}"}
            )

    def validate(self, request: ExecutionRequest) -> ExecutionResources:
        if request.kind != "performance":
            raise ValueError("k6 driver supports performance scenarios only")
        scenario = PerformanceScenario.model_validate(request.spec)
        operations = operations_for(scenario)
        if operations and not any(slo.metric == "workflow_failed" for slo in scenario.slo):
            raise ValueError("multi-step scenarios require a workflow_failed rate SLO")
        self.engine.validate(scenario)
        return ExecutionResources(
            duration_seconds=scenario.total_duration_seconds,
            concurrency=max(s.target for s in scenario.stages),
            rate=max(scenario.expected_rps or 0, max(s.target for s in scenario.stages)),
        )

    def prepare(self, context: DriverContext) -> None:
        self.engine.prepare(context)

    def execute(self, context: DriverContext, request: ExecutionRequest) -> DriverResult:
        scenario = PerformanceScenario.model_validate(request.spec)
        operations = operations_for(scenario)
        if operations:
            if context.authorize_url is None:
                raise PermissionError("multi-step scenarios require target authorization")
            for url in operation_urls(scenario, operations):
                context.authorize_url(url)
        self.engine.stimulate(context, scenario)
        health = self.engine.health(context)
        if (
            health.get("timed_out")
            or health.get("cancelled")
            or health.get("returncode") not in (0, 99)
        ):
            return DriverResult(error=f"engine execution interrupted or failed: {health}")
        observations = self.engine.observe(context, scenario)
        files = [
            DriverArtifact(
                path=str(path),
                kind=("log" if path.suffix == ".log" else "k6-" + path.stem),
                text=path.suffix == ".log",
            )
            for path in context.workdir.iterdir()
            if path.is_file()
        ]
        return DriverResult(performance=observations, artifacts=files, details={"health": health})

    def cleanup(self, context: DriverContext) -> None:
        self.engine.cleanup(context)


def register() -> DriverRegistration:
    return DriverRegistration(MANIFEST, K6Adapter)
