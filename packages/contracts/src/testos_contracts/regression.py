from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .references import VersionRef
from .traceability import CriterionRef


class RegressionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=16, max_length=80)
    source_run_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=4000)
    kind: Literal["regression", "defect"] = "regression"
    test_cases: list[VersionRef] = Field(default_factory=list, max_length=50)
    rule: CriterionRef | None = None
    step_index: int | None = Field(default=None, ge=0, le=99)


class RegressionExecute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=16, max_length=80)
    build_ref: str = Field(min_length=1, max_length=256)
    commit_sha: str = Field(default="", max_length=128)
    confirm_data_effects: bool = False


class BaselineInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(min_length=1, max_length=128)


class IntegrationTokenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=128)
    regression_ids: list[str] = Field(min_length=1, max_length=50)
    allow_execute: bool = False
    expires_in_days: int = Field(default=30, ge=1, le=90)
