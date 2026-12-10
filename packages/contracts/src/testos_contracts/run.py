from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from .drivers import ExecutionBinding
from .enums import ExecutionStatus, Outcome, ReleaseDecision, Validity


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    tenant_id: str = "default"
    created_by: str = "system"
    scenario_id: str
    scenario_version: str
    environment: str
    dataset_version: str | None = None
    executor_version: str
    config_hash: str
    seed: int | None = None
    execution_status: ExecutionStatus = ExecutionStatus.PENDING
    validity: Validity = Validity.INVALID
    outcome: Outcome = Outcome.NOT_ASSESSED
    release_decision: ReleaseDecision = ReleaseDecision.UNDECIDED
    idempotency_key: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    reasons: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    execution_binding: ExecutionBinding | None = None
