from typing import Literal, Self
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator
from testos_contracts import PerformanceScenario


class HttpOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    path: str = Field(pattern=r"^/(?:[A-Za-z0-9_~-][A-Za-z0-9_~./-]*)?$", max_length=200)
    contains: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def validate_path(self) -> Self:
        if "//" in self.path or set(self.path.split("/")) & {".", ".."}:
            raise ValueError("operation paths cannot contain empty or relative segments")
        if not self.contains.strip():
            raise ValueError("provide a non-empty response assertion")
        return self


class OperationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_workflows: int | None = Field(default=None, strict=True, ge=1)
    min_participating_vus: int | None = Field(default=None, strict=True, ge=1)
    session_field: str | None = Field(default=None, pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")
    receipt_clock: Literal["response-v1"] | None = None
    operations: list[HttpOperation] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if self.session_field and len(self.operations) < 2:
            raise ValueError("Session checks need at least two operations")
        if len({operation.id for operation in self.operations}) != len(self.operations):
            raise ValueError("operation IDs must be unique")
        return self


def operations_for(scenario: PerformanceScenario) -> list[HttpOperation]:
    if not scenario.driver_options:
        return []
    options = OperationOptions.model_validate(scenario.driver_options)
    if options.receipt_clock and (
        len(options.operations) != 1
        or not options.min_participating_vus
        or scenario.total_duration_seconds > 60
        or max(s.target for s in scenario.stages) > 5
    ):
        raise ValueError("Receipt clock requires a short, bounded single-operation plan")
    if options.min_participating_vus is not None:
        # Only a stage overlapping the measured window can supply its VUs.
        start = scenario.measurement.start_after_seconds
        end = start + scenario.steady_state_seconds
        elapsed = 0.0
        targets = []
        for stage in scenario.stages:
            until = elapsed + stage.duration_seconds
            if elapsed < end and until > start:
                targets.append(stage.target)
            elapsed = until
        if options.min_participating_vus > max(targets, default=0):
            raise ValueError("Minimum participating VUs exceeds the measurement window load")
    return options.operations


def operation_urls(scenario: PerformanceScenario, operations: list[HttpOperation]) -> list[str]:
    target = urlsplit(str(scenario.target_url))
    if target.username is not None or target.password is not None:
        raise ValueError("credentials in target URLs are unsupported")
    return [
        urlunsplit((target.scheme, target.netloc, operation.path, "", ""))
        for operation in operations
    ]
