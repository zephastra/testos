from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .access import ResourceRef
from .agent import AgentActionRequest
from .enums import AgentActionOutcome, AgentCapability, Permission


class ExecutionBudget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_input_tokens: int = Field(default=100_000, ge=0)
    max_output_tokens: int = Field(default=20_000, ge=0)
    max_cost: float = Field(default=5.0, ge=0, allow_inf_nan=False)
    max_wall_seconds: float = Field(default=600.0, gt=0, allow_inf_nan=False)
    max_tool_calls: int = Field(default=10, ge=0)
    reserved_input_tokens: int = Field(default=0, ge=0)
    reserved_output_tokens: int = Field(default=0, ge=0)
    reserved_cost: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    reserved_tool_calls: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_reservations(self) -> Self:
        if self.reserved_input_tokens > self.max_input_tokens:
            raise ValueError("reserved input tokens exceed budget")
        if self.reserved_output_tokens > self.max_output_tokens:
            raise ValueError("reserved output tokens exceed budget")
        if self.reserved_cost > self.max_cost:
            raise ValueError("reserved cost exceeds budget")
        if self.reserved_tool_calls > self.max_tool_calls:
            raise ValueError("reserved tool calls exceed budget")
        return self

    @property
    def available_input_tokens(self) -> int:
        return self.max_input_tokens - self.reserved_input_tokens

    @property
    def available_output_tokens(self) -> int:
        return self.max_output_tokens - self.reserved_output_tokens

    @property
    def available_cost(self) -> float:
        return self.max_cost - self.reserved_cost

    @property
    def available_tool_calls(self) -> int:
        return self.max_tool_calls - self.reserved_tool_calls


class BudgetReservation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reservation_id: str = Field(min_length=1, max_length=128)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cost: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    tool_calls: int = Field(default=0, ge=0)
    wall_seconds: float = Field(default=0.0, ge=0, allow_inf_nan=False)


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]*$")
    version: str = Field(default="1", max_length=32)
    capability: AgentCapability
    required_permission: Permission | None = None
    parameter_schema: dict[str, object] = Field(default_factory=dict)
    side_effects: Literal["none", "draft", "external"] = "none"
    enabled: bool = False
    max_calls_per_session: int = Field(default=1, ge=0)


class ToolInvocation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    invocation_id: str = Field(min_length=1, max_length=128)
    request: AgentActionRequest
    tool_name: str = Field(min_length=1, max_length=64)
    tool_version: str = Field(default="1", max_length=32)
    arguments: dict[str, object] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_argument_size(self) -> Self:
        if len(self.model_dump_json().encode("utf-8")) > 16384:
            raise ValueError("tool arguments exceed 16 KiB")
        return self


class ToolExecutionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    invocation_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(min_length=1, max_length=128)
    agent_principal_id: str = Field(min_length=1, max_length=128)
    tool_name: str = Field(min_length=1, max_length=64)
    request_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    outcome: AgentActionOutcome
    status: Literal["PENDING", "SUCCEEDED", "FAILED", "CANCELLED"] = "PENDING"
    approval_id: str | None = None
    reservation_id: str | None = None
    resource: ResourceRef | None = None
    result_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    reasons: tuple[str, ...] = ()
    started_at: datetime | None = None
    finished_at: datetime | None = None
