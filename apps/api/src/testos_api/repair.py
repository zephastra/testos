from copy import deepcopy
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from testos_contracts import BrowserScenario
from testos_storage import scenario_hash


class LocatorChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step: int = Field(ge=1, le=100)
    test_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")


class LocatorApproval(LocatorChange):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


def candidate_revision(
    scenario: BrowserScenario,
    change: LocatorChange,
    report: dict[str, Any],
) -> tuple[BrowserScenario, dict[str, Any]]:
    run = report["run"]
    if (
        run["execution_status"] != "ERROR"
        or run["config_hash"] != scenario_hash(scenario)
        or change.step > len(scenario.steps)
    ):
        raise ValueError("运行或计划版本不符合定位修复条件")
    original = scenario.steps[change.step - 1]
    condition = original.get("condition") or {}
    if original.get("type") != "wait_for" or condition.get("kind") != "visible":
        raise ValueError("首版只允许修改等待元素可见的失败步骤")
    if not any(
        record.get("index") == change.step
        and record.get("action") == "wait_for"
        and record.get("passed") is False
        for record in report["details"].get("steps", [])
    ):
        raise ValueError("当前运行没有对应的等待失败证据")
    before = condition.get("locator")
    after = {"strategy": "testid", "value": change.test_id}
    if not before or before == after:
        raise ValueError("必须提供一个与本次失败不同的定位")
    spec = scenario.model_dump(mode="json")
    steps = deepcopy(spec["steps"])
    steps[change.step - 1]["condition"]["locator"] = after
    spec["steps"] = steps
    candidate = BrowserScenario.model_validate(spec)
    digest = scenario_hash(candidate)
    spec["id"] = f"repair-{run['id']}-{digest[:16]}"
    revision = BrowserScenario.model_validate(spec)
    return revision, {
        "step": change.step,
        "before": before,
        "after": after,
        "source_version": run["config_hash"],
        "candidate_id": revision.id,
        "digest": scenario_hash(revision),
    }
