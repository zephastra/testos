from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TargetAuthorization(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    target: str
    host: str
    ports: list[int] = Field(min_length=1)
    schemes: list[str] = Field(min_length=1)
    path_prefixes: list[str] = Field(default_factory=list, min_length=1)
    max_rate: int = Field(gt=0)
    max_concurrency: int = Field(gt=0)
    max_duration_seconds: int = Field(gt=0)
    proof_type: str
    verified_at: datetime
    expires_at: datetime

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at <= now
