from typing import Self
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

    operations: list[HttpOperation] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({operation.id for operation in self.operations}) != len(self.operations):
            raise ValueError("operation IDs must be unique")
        return self


def operations_for(scenario: PerformanceScenario) -> list[HttpOperation]:
    if not scenario.driver_options:
        return []
    return OperationOptions.model_validate(scenario.driver_options).operations


def operation_urls(scenario: PerformanceScenario, operations: list[HttpOperation]) -> list[str]:
    target = urlsplit(str(scenario.target_url))
    if target.username is not None or target.password is not None:
        raise ValueError("credentials in target URLs are unsupported")
    return [
        urlunsplit((target.scheme, target.netloc, operation.path, "", ""))
        for operation in operations
    ]
