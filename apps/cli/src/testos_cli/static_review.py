"""Pinned static checks. Existing test examples are the only local oracle."""

from pathlib import Path
from typing import Any

from testos_kernel import mutation

from .project_scan import fingerprint
from .review_methods import pinned

Record = dict[str, Any]
METHOD = "static-mutation/v1"


def plan_for_static(root: Path, data: Record) -> Record:
    return {
        "project": fingerprint(str(root.resolve())),
        "method": METHOD,
        "runner": fingerprint(
            [Path(f).read_text(encoding="utf8") for f in (mutation.__file__, __file__)]
        ),
        "cases": pinned(data),
    }


def evaluate_static(root: Path, data: Record, key: str) -> Record:
    plan = plan_for_static(root, data)
    if not plan["cases"] or fingerprint(plan) != key or data["truncated"]:
        return {
            "gate": "INCONCLUSIVE",
            "gap": "断言、分析器或范围已变化，请重新审查。",
            "cases": [],
        }
    records: list[Record] = []
    for group in data["mutation"]:
        for idx, case in enumerate(group["cases"]):
            status = "INCONCLUSIVE"
            actual = None
            if group["results"]:
                actual = group["results"][idx]
                status = "PASS" if actual == case["expected"] else "BLOCK"
            records.append({**plan["cases"][len(records)], "actual": actual, "status": status})
    blocked = [i for i, c in enumerate(records, 1) if c["status"] == "BLOCK"]
    review = [i for i, c in enumerate(records, 1) if c["status"] == "INCONCLUSIVE"]
    survivors = [m["probe"] for g in data["mutation"] for m in g["mutants"] if "probe" in m]
    gate = "BLOCK" if blocked else "INCONCLUSIVE" if review else "PASS"
    return {
        "gate": gate,
        "gap": "存在不支持的表达式或结果类型" if review else "",
        "cases": records,
        "mutation": data["mutation"],
        "evidence": {
            "criterion": "静态整数表达式与固定断言，变异仅供参考",
            "review_plan": key,
            "blocked": blocked,
            "review": review,
            "suggested_inputs": sorted(set(survivors))[:20],
            "counterexamples": [
                {k: records[i - 1][k] for k in ("input", "expected", "actual")} for i in blocked[:3]
            ],
        },
    }
