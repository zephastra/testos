from typing import Any


def action_type(action: dict[str, Any]) -> str:
    value = action.get("type") or action.get("action")
    if not isinstance(value, str) or not value:
        raise ValueError("Step action requires a string 'type'.")
    return value


def dsl_target(
    dsl: dict[str, Any], project_target_type: str, project_config: dict[str, Any]
) -> dict[str, Any]:
    target = dsl.get("target")
    if not isinstance(target, dict):
        target = {}

    merged = {"type": project_target_type, **project_config, **target}
    merged.setdefault("type", project_target_type)
    return merged
