"""Local method suggestions and scoped, non-executing assertion analysis."""

import re
from typing import Any

from testos_kernel.mutation import check

Record = dict[str, Any]
METHODS = {
    "boundary": (
        r"超过|至少|小于|不超过|阈值|[><]|threshold|at least|less than",
        "integer-predicate/v1",
        "确认整数单位、比较符和目标函数",
    ),
    "state-transition": (
        r"状态|之前|之后|才能|after|before|state",
        "machine",
        "缺少已确认的状态与事件模型",
    ),
    "idempotence": (
        r"重复|重试|仅一次|retry|duplicate|only once",
        "scenario",
        "确认业务标识、操作和可观测副作用",
    ),
    "latency": (
        r"毫秒|延迟|响应时间|\d\s*ms\b|latency|p95",
        "timing",
        "确认起止事件、时钟和采样方式",
    ),
    "load": (r"并发|吞吐|压测|concurren|throughput", "k6", "确认目标、授权负载和验收阈值"),
    "consistency": (r"一致|相等|相同|equal|same as", "metamorphic", "确认输入转换和预期关系"),
    "access": (
        r"权限|无权|禁止访问|permission|access denied",
        "scenario",
        "确认角色、资源与允许操作",
    ),
}


def suggest(text: str) -> list[Record]:
    return [
        dict(method=name, candidate=driver, gap=gap)
        for name, (pattern, driver, gap) in METHODS.items()
        if re.search(pattern, text, re.I)
    ] or [dict(method="manual", candidate=None, gap="尚无匹配方法，需要明确可观察结果")]


def proposals(rule: Record, draft: Record) -> list[Record]:
    rows = []
    for case in draft["result"]["cases"]:
        quote = case.get("basis")
        if not isinstance(quote, str) or not quote.strip() or quote not in rule["text"]:
            raise ValueError("AI 草案缺少可核对的原文依据")
        rows.append(
            dict(
                case=case,
                source=rule["source"],
                line=rule["line"],
                quote=quote,
                methods=suggest(quote),
                status="UNCONFIRMED",
            )
        )
    return rows


def analyze(models: dict[tuple[str, str], list[Record]], examples: list[Record]) -> list[Record]:
    groups: dict[tuple[str, str], list[Record]] = {}
    for case in examples:
        key = case["module"], case["function"]
        groups.setdefault(key, []).append(case)
    output = []
    for key, cases in groups.items():
        entries = models.get(key, [])
        if len(entries) != 1 or not entries[0].get("operator"):
            continue
        model = entries[0]
        report = check(model["operator"], model["constant"], cases)
        output.append({**model, **report, "cases": cases})
    return output


def pinned(data: Record) -> list[Record]:
    return [
        {**case, "source": group["source"], "basis": "existing-assertion"}
        for group in data["mutation"]
        for case in group["cases"]
    ]


def details(data: Record) -> str:
    lines = []
    for group in data["mutation"]:
        label = group["cases"][0]["function"]
        if group["status"] != "ANALYZED":
            lines.append(f"{label} · 原断言不符或类型不支持，未计变异")
            continue
        for m in group["mutants"]:
            if not m["detected_by"]:
                probe = (
                    f"建议检查输入 {m['probe']}，两种结果为 {m['original']} / {m['changed']}"
                    if "probe" in m
                    else "未找到区分输入，可能等价"
                )
                lines.append(f"{label} · {group['operator']} → {m['replacement']} 未检出 · {probe}")
    count = sum(len(g["mutants"]) for g in data["mutation"])
    detected = sum(bool(m["detected_by"]) for g in data["mutation"] for m in g["mutants"])
    missing = data.get("assertions_scanned", 0) - sum(len(g["cases"]) for g in data["mutation"])
    if missing > 0:
        lines.insert(0, f"另有 {missing} 条断言无法关联到唯一支持的表达式，未计分")
    heading = (
        f"静态变异 · 已识别 {len(data['mutation'])} 个函数 · 检出 {detected}/{count}"
        if count
        else "静态变异 · 无可计分样本"
    )
    return "\n".join(
        [
            heading,
            *lines[:5],
            *(
                f"{r['source']}:{r['line']} · {m['method']} · {m['gap']}"
                for r in data["rules"][:3]
                for m in r["methods"][:2]
            ),
        ]
    )
