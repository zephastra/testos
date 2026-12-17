"""Comparable descriptions of native plans and results, never execution authority."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .enums import ExecutionStatus, Outcome, ReleaseDecision, Validity
from .run import Run
from .scenario import PerformanceScenario
from .scenarios import Scenario

Name = Annotated[str, Field(min_length=1)]
Names = Annotated[tuple[Name, ...], Field(min_length=1)]
Gate = Literal["PASS", "BLOCK", "INCONCLUSIVE"]


class VerificationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    protocol: Literal["testos-verification/1"] = "testos-verification/1"
    origin: Literal["local", "worker"]
    plan_ref: Name
    target_kind: Name
    objective: Name
    methods: Names
    drivers: Names
    metrics: Names
    observed_only: tuple[Name, ...] = ()


class VerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    plan: VerificationPlan
    evidence_ref: Name
    variant: Literal["candidate", "fixed-control", "run"]
    gate: Gate

    @classmethod
    def from_run(cls, scenario: Scenario, run: Run) -> "VerificationResult":
        """Summarize the evaluated scope. Preserve the native release decision separately."""
        if scenario.id != run.scenario_id:
            raise ValueError("run and scenario do not match")
        performance = isinstance(scenario, PerformanceScenario)
        plan = VerificationPlan(
            origin="worker",
            plan_ref=run.config_hash,
            target_kind="http" if performance else "web",
            objective="performance" if performance else "functional",
            methods=("load",) if performance else ("scenario",),
            drivers=(scenario.executor,),
            metrics=tuple(s.metric for s in scenario.slo)
            if isinstance(scenario, PerformanceScenario)
            else ("assertions",),
        )
        gate: Gate = "INCONCLUSIVE"
        if run.execution_status == ExecutionStatus.COMPLETED and run.validity == Validity.VALID:
            if run.outcome == Outcome.FAIL or run.release_decision == ReleaseDecision.BLOCK:
                gate = "BLOCK"
            elif run.outcome == Outcome.PASS:
                gate = "PASS"
        return cls(plan=plan, variant="run", gate=gate, evidence_ref=run.id)
