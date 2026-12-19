"""Read-only workflow checks. Never import a project or invoke a project hook."""

import ast
import json
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4

from testos_kernel.strength import OPS, Contract, predicate, predicate_node, strength

from .guided import review_files
from .project_engine import put
from .project_history import home
from .project_scan import PRIVATE, fingerprint, scan

Row = dict[str, Any]


def targets(files: dict[str, bytes]) -> list[Row]:
    rows = []
    for path, raw in files.items():
        if not path.endswith(".py"):
            continue
        try:
            source = raw.decode("utf-8-sig")
            body = ast.parse(source).body
        except (ValueError, SyntaxError, RecursionError):
            continue
        names = Counter(fn.name for fn in body if isinstance(fn, ast.FunctionDef))
        for fn in body:
            if not isinstance(fn, ast.FunctionDef) or names[fn.name] != 1:
                continue
            try:
                _, bound = predicate_node(fn)
            except (TypeError, ValueError, SyntaxError, RecursionError):
                continue
            rows.append(dict(source=path, function=fn.name, probes=[bound - 1, bound, bound + 1]))
            if len(rows) >= 32:
                return rows
    return rows


def saved_rule(root: Path, files: dict[str, bytes]) -> Row | None:
    # A project-supplied draft only. It cannot authorize execution or change Agent approval.
    try:
        folder = root / ".git" / "testos-agent"

        def load(name: str) -> Row:
            p = folder / name
            if p.resolve(strict=True) != p or not p.is_file() or p.stat().st_size > 65536:
                raise ValueError
            data = json.loads(p.read_bytes())
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            return data

        policy = load("policy.json")
        rule = Contract.model_validate(load("acceptance.json"))
        source = policy["source"]
        if (
            policy["root"] != str(root)
            or policy["rule"] != rule.model_dump()
            or not source.endswith(".py")
            or source not in files
            or PRIVATE.search(rule.criterion)
        ):
            return None
        _, bound = predicate(files[source].decode("utf-8-sig"), rule.function)
        probes = sorted(
            set(rule.examples) | {b + d for b in (rule.threshold, bound) for d in (-1, 0, 1)}
        )
        return dict(source=source, rule=rule.model_dump(), probes=probes)
    except (
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        KeyError,
        SyntaxError,
        RecursionError,
        RuntimeError,
    ):
        return None


def describe(root: Path, data: Row, files: dict[str, bytes]) -> Row:
    return dict(
        snapshot=data["snapshot"],
        saved=saved_rule(root, files),
        targets=targets(files),
        rules=[{k: r[k] for k in ("source", "line", "text")} for r in data["rules"][:30]],
    )


def validate_cases(items: list[Row], requirement: str, probes: list[int]) -> list[Row]:
    if not items or len(items) > 12:
        raise ValueError("需要 1 至 12 个边界样本")
    seen: set[int] = set()
    rows = []
    for item in items:
        value, expected, basis = item["input"], item["expected"], item["basis"]
        if (
            type(value) is not int
            or abs(value) > 10**15 + 1
            or value in seen
            or type(expected) is not bool
            or not isinstance(basis, str)
            or not basis.strip()
            or basis not in requirement
        ):
            raise ValueError("用例参数、预期结果或需求引用无效")
        seen.add(value)
        rows.append(dict(input=value, expected=expected, basis=basis))
    if not seen.intersection(probes):
        raise ValueError("缺少边界样本")
    return rows


def prepare(root: Path, req: Row) -> tuple[Row, dict[str, bytes]]:
    files: dict[str, bytes] = {}
    data = scan(root, inventory=files)
    if req["snapshot"] != data["snapshot"]:
        raise ValueError("项目已变化，请重新扫描")
    method = req["method"]
    plan: Row = dict(
        method=method,
        version=1,
        project=fingerprint(str(root)),
        snapshot=data["snapshot"],
        incomplete=bool(data["skipped"] or data["truncated"]),
    )
    if method in {"syntax", "analysis"}:
        if method == "analysis":
            from .api_inventory import routes
            from .static_hints import Hint, hints

            findings: list[Hint] = []
            total = 0
            for name, raw in files.items():
                if name.endswith(".py"):
                    for line, kind in hints(raw):
                        total += 1
                        if len(findings) < 50:
                            findings.append(dict(file=name, line=line, kind=kind))
            plan["analysis"] = dict(**routes(files), hints=findings, count=total)
        if not review_files(files)["checked"]:
            raise ValueError("没有可检查的 Python 或 JSON 文件")
    elif method == "saved":
        saved = saved_rule(root, files)
        if not saved or saved != req["saved"]:
            raise ValueError("独立规则已变化，请重新扫描")
        plan["saved"] = saved
    elif method == "examples":
        target = req["target"]
        text = req["requirement"]
        if (
            target not in targets(files)
            or not 1 <= len(text.strip()) <= 1000
            or PRIVATE.search(text)
        ):
            raise ValueError("请核对目标函数并填写脱敏需求")
        plan.update(target=target, requirement=text)
        if req.get("cases") is not None:
            plan["cases"] = validate_cases(req["cases"], text, target["probes"])
    else:
        raise ValueError("未知检查方式")
    return plan, files


def model_draft(plan: Row, generate: Any, digest: str | None) -> Row:
    payload = dict(requirement=plan["requirement"], probes=plan["target"]["probes"])
    reply = generate(payload, digest)
    if not isinstance(reply, dict):
        raise ValueError("Expected a model response object")
    if not digest:
        return reply
    cases = []
    for row in reply["result"]["cases"]:
        args = json.loads(row["check"])
        if not isinstance(args, list) or len(args) != 1:
            raise ValueError("仅支持单个整数参数")
        cases.append(dict(input=args[0], expected=json.loads(row["expected"]), basis=row["basis"]))
    return {"cases": validate_cases(cases, plan["requirement"], payload["probes"])}


def run(root: Path, plan: Row, files: dict[str, bytes], approved: str) -> Row:
    key = fingerprint(plan)
    if key != approved:
        raise ValueError("计划已变化，请重新确认")
    syntax = review_files(files)
    rows = []
    if plan["method"] == "saved":
        saved = plan["saved"]
        rule = Contract.model_validate(saved["rule"])
        source = files[saved["source"]].decode("utf-8-sig")
        evidence = strength(source, rule)
        op, bound = predicate(source, rule.function)
        rows = [
            dict(
                input=v, expected=OPS[rule.comparison](v, rule.threshold), actual=OPS[op](v, bound)
            )
            for v in evidence["inputs"]
        ]
        gate = evidence["gate"]
    elif plan["method"] == "examples":
        target = plan["target"]
        op, bound = predicate(files[target["source"]].decode("utf-8-sig"), target["function"])
        rows = [
            dict(input=c["input"], expected=c["expected"], actual=OPS[op](c["input"], bound))
            for c in plan["cases"]
        ]
        # Reviewed examples can surface counterexamples, never authorize release.
        gate = "BLOCK" if any(r["expected"] != r["actual"] for r in rows) else "INCONCLUSIVE"
    else:
        gate = "INCONCLUSIVE" if plan.get("analysis", {}).get("count") else "CHECKED"
    if syntax["total"]:
        gate = "BLOCK"
    elif plan["incomplete"] and gate != "BLOCK":
        gate = "INCONCLUSIVE"
    report = dict(
        plan=key,
        scope=plan["method"],
        gate=gate,
        rows=rows,
        **({"analysis": plan["analysis"]} if "analysis" in plan else {}),
        syntax=syntax,
        snapshot=plan["snapshot"],
        incomplete=plan["incomplete"],
    )
    folder = home(root) / "workflow-checks" / key
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError("无效的证据目录")
    path = folder / ("run-" + uuid4().hex + ".json")
    put(path, dict(report, definition=plan))
    return dict(report, path=str(path))
