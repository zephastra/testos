from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field


class RunObservations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    metrics: dict[str, float] = Field(default_factory=dict)
    request_count: int = Field(default=0, ge=0)
    error_count: int = Field(default=0, ge=0)
    dropped_iterations: int = Field(default=0, ge=0)
    achieved_rps: float | None = Field(default=None, ge=0)
    expected_rps: float | None = Field(default=None, gt=0)
    generator_cpu_max: float | None = Field(default=None, ge=0)
    generator_cpu_sustained_max_seconds: float | None = Field(default=None, ge=0)
    clock_skew_ms: float | None = Field(default=None, ge=0)
    steady_state_seconds: float | None = Field(default=None, ge=0)
    captured_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
