"""Local functional tests; deliberately separate from performance scenarios."""

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import ExecutionStatus, Outcome, ReleaseDecision, Validity
from .evidence import Artifact


class GuiScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    target: dict[str, Any]
    steps: list[dict[str, Any]] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_steps(self) -> Self:
        platform = self.target.get("type")
        common = {"click", "type", "press", "assert", "screenshot"}
        actions = {
            "web": common | {"open", "select", "wait_for"},
            "windows": common | {"launch_app", "connect_window"},
        }
        if platform not in actions:
            raise ValueError("target.type must be web or windows")
        for step in self.steps:
            kind = step.get("type") or step.get("action")
            if kind not in actions[platform]:
                raise ValueError(f"unsupported {platform} action: {kind}")
            if kind == "assert" and not step.get("assertion", {}).get("kind"):
                raise ValueError("assert requires assertion.kind")
            if kind == "screenshot":
                name = step.get("name", "screenshot")
                if not isinstance(name, str) or not name or any(c in name for c in "/\\:"):
                    raise ValueError("screenshot name must be a filename component")
        if not any((s.get("type") or s.get("action")) == "assert" for s in self.steps):
            raise ValueError("at least one explicit assertion is required")
        return self


class GuiStepRecord(BaseModel):
    index: int
    action: str
    status: Literal["PASSED", "FAILED", "ERROR"]
    message: str = ""
    verifier_result: dict[str, Any] = Field(default_factory=dict)


class GuiReport(BaseModel):
    run_id: str
    scenario_id: str
    execution_status: ExecutionStatus
    validity: Validity
    outcome: Outcome
    release_decision: ReleaseDecision
    reasons: list[str] = Field(default_factory=list)
    steps: list[GuiStepRecord] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)
