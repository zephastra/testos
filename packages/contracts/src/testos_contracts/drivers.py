from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .observation import RunObservations


class DriverManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]*$")
    name: str
    version: str
    api_version: Literal["testos-driver/1"] = "testos-driver/1"
    engine: str
    kinds: list[str]
    capabilities: dict[str, bool] = Field(default_factory=dict)
    platforms: list[str] = Field(default_factory=list)
    scenario_schema: dict[str, Any] = Field(default_factory=dict)


class EngineProbe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    available: bool
    version: str | None = None
    executable: str | None = None
    fingerprint: str | None = None
    reason: str = ""


class ExecutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    spec: dict[str, Any]


class ExecutionResources(BaseModel):
    duration_seconds: float = Field(gt=0)
    concurrency: int = Field(ge=1)
    rate: float = Field(ge=0)


class DriverArtifact(BaseModel):
    path: str
    kind: str
    text: bool = False
    redact: bool = True


class CheckObservation(BaseModel):
    index: int
    name: str
    passed: bool
    details: dict[str, Any] = Field(default_factory=dict)


class DriverResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    performance: RunObservations | None = None
    checks: list[CheckObservation] = Field(default_factory=list)
    artifacts: list[DriverArtifact] = Field(default_factory=list)
    error: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class DriverLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_duration_seconds: int = Field(default=3600, ge=1, le=3600)
    max_concurrency: int = Field(default=100, ge=1, le=1000)
    max_parallel_runs: int = Field(default=1, ge=1, le=10)


class DriverSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    limits: DriverLimits = Field(default_factory=DriverLimits)


class ExecutionBinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    driver_id: str
    driver_version: str
    engine_version: str
    engine_fingerprint: str
    node_id: str
    configuration: DriverSettings
    configuration_hash: str
    installation_id: str | None = None
    installation_revision: int | None = None
    engine_configuration: dict[str, str] = Field(default_factory=dict)
    bound_at: datetime
