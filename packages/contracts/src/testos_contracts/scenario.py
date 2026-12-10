from datetime import UTC, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from .enums import OracleSourceKind, ScenarioKind
from .references import VersionRef


class Stage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duration: str
    target: int = Field(ge=0)

    @property
    def duration_seconds(self) -> float:
        value = self.duration.strip().lower()
        if value.endswith("ms"):
            return float(value[:-2]) / 1000
        if value.endswith("s"):
            return float(value[:-1])
        if value.endswith("m"):
            return float(value[:-1]) * 60
        raise ValueError(f"unsupported duration: {self.duration}")

    @model_validator(mode="after")
    def validate_duration(self) -> Self:
        if self.duration_seconds <= 0:
            raise ValueError("stage duration must be positive")
        return self


class OracleSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: OracleSourceKind
    ref: str
    version_hash: str


class Oracle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assertion: str
    source: OracleSource
    approved_by: str | None = None
    blocking: bool = True


class MeasurementWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window: Literal["steady_state"] = "steady_state"
    start_after_seconds: float = Field(default=0.0, ge=0)
    steady_state_seconds: float | None = Field(default=None, gt=0)
    min_samples: int = Field(default=1000, ge=1)


class ValidityPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generator_cpu_max: float = Field(default=0.80, gt=0, le=1)
    generator_cpu_sustained_seconds: float = Field(default=10.0, gt=0)
    achieved_rate_min_ratio: float = Field(default=0.95, gt=0, le=1)
    clock_skew_max_ms: float = Field(default=100.0, ge=0)


class Slo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str
    expression: str


class Repetition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    runs: int = Field(default=5, ge=1)
    ordering: Literal["interleaved"] = "interleaved"


class RegressionThresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    p95_relative: float = Field(default=0.10, ge=0)
    error_rate_absolute: float = Field(default=0.005, ge=0)


class ComparisonPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline: str | None = None
    regression_thresholds: RegressionThresholds = Field(default_factory=RegressionThresholds)


class RunPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_cost: float = Field(default=5.0, ge=0)
    max_parallel_runs: int = Field(default=2, ge=1)
    production_execution: Literal["deny", "approval"] = "deny"


class PerformanceScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[ScenarioKind.PERFORMANCE] = ScenarioKind.PERFORMANCE
    id: str
    target: str
    environment: str
    authorization: str
    dataset: str | None = None
    executor: str = Field(default="k6", pattern=r"^[a-z][a-z0-9_-]*$")
    target_url: HttpUrl
    expected_rps: float | None = Field(default=None, gt=0)
    stages: list[Stage] = Field(min_length=1)
    measurement: MeasurementWindow = Field(default_factory=MeasurementWindow)
    validity: ValidityPolicy = Field(default_factory=ValidityPolicy)
    slo: list[Slo] = Field(min_length=1)
    repetition: Repetition = Field(default_factory=Repetition)
    comparison: ComparisonPolicy = Field(default_factory=ComparisonPolicy)
    policy: RunPolicy = Field(default_factory=RunPolicy)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    test_cases: list[VersionRef] = Field(default_factory=list, max_length=50)
    driver_options: dict[str, object] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_measurement_window(self) -> Self:
        if len(self.stages) > 1 and self.measurement.steady_state_seconds is None:
            raise ValueError(
                "multi-stage scenarios require an explicit "
                "measurement.steady_state_seconds window"
            )
        window_start = self.measurement.start_after_seconds
        window_end = window_start + self.steady_state_seconds
        if window_end > self.total_duration_seconds + 1e-9:
            raise ValueError("measurement window extends beyond the total scenario duration")

        constant_load_windows: list[tuple[float, float]] = []
        stage_start = 0.0
        previous_target: int | None = None
        for index, stage in enumerate(self.stages):
            stage_end = stage_start + stage.duration_seconds
            if index == 0 or stage.target == previous_target:
                touches_previous_window = (
                    constant_load_windows
                    and abs(constant_load_windows[-1][1] - stage_start) < 1e-9
                )
                if touches_previous_window:
                    constant_load_windows[-1] = (constant_load_windows[-1][0], stage_end)
                else:
                    constant_load_windows.append((stage_start, stage_end))
            stage_start = stage_end
            previous_target = stage.target
        window_has_constant_load = any(
            window_start >= constant_start - 1e-9 and window_end <= constant_end + 1e-9
            for constant_start, constant_end in constant_load_windows
        )
        if not window_has_constant_load:
            raise ValueError("measurement window must lie within a constant-load stage")
        return self

    @property
    def total_duration_seconds(self) -> float:
        return sum(stage.duration_seconds for stage in self.stages)

    @property
    def steady_state_seconds(self) -> float:
        if self.measurement.steady_state_seconds is not None:
            return self.measurement.steady_state_seconds
        return self.total_duration_seconds
