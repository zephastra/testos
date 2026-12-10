from pydantic import BaseModel, ConfigDict


class Artifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    step_id: str | None = None
    kind: str
    path: str
    sha256: str
    size: int
    redaction_applied: bool
    retention_class: str
    legal_hold: bool = False
