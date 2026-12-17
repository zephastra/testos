"""Check a project's pinned predicate independently of the project's own test suite."""

from pathlib import Path
from typing import Any

from .agent_hook import digest, evaluate, read, registered

Record = dict[str, Any]


def policy_for(root: Path, state: Path) -> Record | None:
    path = state / "policy.json"
    if not path.exists():
        return None
    try:
        policy = read(path)
        if policy["root"] != str(root) or not registered(root, policy):
            return {}
        return policy if policy["rule"] is not None else None
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        return {}


def assess(root: Path, policy: Record | None) -> Record | None:
    if policy is None:
        return None
    if not policy:
        return {"gate": "INCONCLUSIVE", "gap": "项目配置或验收规则已更改，请复核。"}
    # Syntax and unrelated files are accounted for separately in the runner.
    result = evaluate(root, policy, {"checks": []})
    return {
        "gate": result["gate"],
        "digest": digest(policy),
        "source": policy["source"],
        "evidence": result.get("evidence", {}),
        "gap": result.get("gap", ""),
    }


def explain(result: Record) -> str:
    gate = result["gate"]
    evidence = result.get("evidence", {})
    samples = evidence.get("counterexamples", [])
    if "path" in evidence:
        route = " → ".join(evidence["path"]) or evidence.get("gap", "初始状态")
        detail = (
            f"已核对 {evidence['pairs']} 个状态对 · {route}" if gate != "PASS" else "状态模型一致"
        )
    elif samples:
        sample = samples[0]
        detail = f"输入 {sample['input']}，预期 {sample['expected']}，实际 {sample['actual']}"
    elif result.get("gap"):
        detail = result["gap"]
    elif gate == "INCONCLUSIVE":
        gaps = sorted({m["counterexample"] for m in evidence.get("mutants", []) if not m["killed"]})
        detail = f"样本不足，建议增加输入 {gaps}"
    else:
        detail = f"已检查 {len(evidence.get('inputs', []))} 个整数样本"
    return f"独立规则 {gate} · {detail}"
