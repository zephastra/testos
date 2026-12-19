from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class ProjectEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=128)
    status: Literal["ACTIVE", "SUSPENDED"]


class ProjectSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1, max_length=128)
    run_id: UUID
    task_id: UUID
    version_id: UUID | None = None
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    state: Literal["blocked", "review", "done"]
    created_at: AwareDatetime
    blocked: int = Field(strict=True, ge=0, le=24)
    steps: int = Field(strict=True, ge=1, le=24)

    @model_validator(mode="after")
    def validate_counts(self) -> "ProjectSummary":
        if self.blocked > self.steps or bool(self.blocked) != (self.state == "blocked"):
            raise ValueError("inconsistent summary")
        return self
