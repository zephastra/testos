from testos_contracts import PerformanceScenario, RunObservations
from testos_driver_sdk import DriverContext, DriverRegistry

from .compiler import compile_scenario
from .parser import K6RunResult, parse_summary
from .runner import K6Runner


class K6Driver:
    name = "k6"
    version = "0.1.0"

    def __init__(self, runner: K6Runner | None = None) -> None:
        self.runner = runner or K6Runner()
        self._last_result: K6RunResult | None = None

    def capabilities(self) -> dict[str, object]:
        return {
            "protocols": ["http", "https"],
            "distributed": False,
            "cancellable": True,
            "retryable": False,
            "streaming_metrics": False,
            "requires_target_authorization": True,
        }

    def validate(self, scenario: PerformanceScenario) -> None:
        if scenario.executor != self.name:
            raise ValueError(f"scenario executor does not match driver: {scenario.executor}")
        if not scenario.stages:
            raise ValueError("scenario must contain at least one stage")
        if scenario.total_duration_seconds <= 0:
            raise ValueError("scenario duration must be positive")

    def prepare(self, context: DriverContext) -> None:
        context.workdir.mkdir(parents=True, exist_ok=True)

    def stimulate(self, context: DriverContext, scenario: PerformanceScenario) -> None:
        script = compile_scenario(scenario)
        self._last_result = self.runner.run(context, scenario, script)

    def observe(self, context: DriverContext, scenario: PerformanceScenario) -> RunObservations:
        if self._last_result is None:
            raise RuntimeError("driver has not been stimulated")
        if not self._last_result.summary_path.exists():
            raise RuntimeError("k6 did not produce a summary export")
        if not self._last_result.points_path.exists():
            raise RuntimeError("k6 did not produce raw metric points")
        return parse_summary(
            self._last_result.summary_path,
            run_id=context.run_id,
            scenario=scenario,
            generator_cpu_max=self._last_result.generator_cpu_max,
            generator_cpu_sustained_max_seconds=(
                self._last_result.generator_cpu_sustained_max_seconds
            ),
            points_path=self._last_result.points_path,
        )

    def health(self, context: DriverContext) -> dict[str, object]:
        if self._last_result is None:
            return {"status": "NOT_RUN"}
        return {
            "status": "COMPLETED",
            "returncode": self._last_result.returncode,
            "timed_out": self._last_result.timed_out,
            "cancelled": self._last_result.cancelled,
            "generator_cpu_max": self._last_result.generator_cpu_max,
            "generator_cpu_sustained_max_seconds": (
                self._last_result.generator_cpu_sustained_max_seconds
            ),
        }

    def cleanup(self, context: DriverContext) -> None:
        self._last_result = None


def create_default_registry() -> DriverRegistry:
    from .plugin import MANIFEST, K6Adapter
    registry = DriverRegistry()
    registry.register(MANIFEST, K6Adapter)
    return registry
