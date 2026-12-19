"""Read-only discovery, opt-in requirement analysis and pinned example replay."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from .project_history import home
from .project_scan import fingerprint, scan
from .static_review import METHOD, evaluate_static, plan_for_static

Record = dict[str, Any]
RUNNER = Path(__file__).with_name("example_runner.py")


def put(path: Path, data: Any) -> None:
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)


PAIR = RUNNER.with_name("relation_runner.py")


def plan_for(root: Path, inventory: Record, *, include_pairs: bool = True) -> Record:
    plan: Record = {
        "project": fingerprint(str(root.resolve())),
        "method": "literal-examples/v1",
        "runner": fingerprint(RUNNER.read_text(encoding="utf8")),
        "cases": [
            {
                k: v
                for k, v in c.items()
                if k not in ("assertion_files", "same_input_signal", "doctest_signal")
            }
            for c in inventory["cases"]
            if include_pairs or c["basis"] != "sequence-equivalence"
        ],
    }
    if any(c["basis"] == "sequence-equivalence" for c in plan["cases"]):
        plan.update(
            method="literal-examples/v2",
            relation_runner=fingerprint(PAIR.read_text(encoding="utf8")),
        )
    return plan


def save_scan(root: Path, data: Record, *, mutation: bool = False) -> Path:
    plan = plan_for_static(root, data) if mutation else plan_for(root, data)
    store = home(root)
    directory = store / fingerprint(plan)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "plan.json"
    if not path.exists():
        put(path, plan)
    if json.loads(path.read_text(encoding="utf8")) != plan:
        raise ValueError("计划内容异常，请检查历史记录")
    put(directory / f"scan-{uuid4().hex}.json", data)
    return path


def run(root: Path, key: str) -> tuple[Record, Path]:
    root = root.resolve(strict=True)
    if len(key) != 64 or set(key) - set("0123456789abcdef"):
        raise ValueError("需要完整计划编号")
    directory = home(root) / key
    path = directory / "plan.json"
    plan = json.loads(path.read_text(encoding="utf8"))
    inventory = scan(root)
    if plan.get("method") == METHOD and fingerprint(plan) == key:
        result_static = evaluate_static(root, inventory, key)
        if not result_static["cases"]:
            raise ValueError(result_static["gap"])
        if (
            inventory["snapshot"] != scan(root)["snapshot"]
            or fingerprint(json.loads(path.read_text(encoding="utf8"))) != key
        ):
            raise ValueError("静态检查期间项目或计划已变化")
        prefix_static = uuid4().hex
        report_static = directory / f"run-{prefix_static}.json"
        result_static.update(
            snapshot=inventory["snapshot"],
            counts={
                s: sum(r["status"] == s for r in result_static["cases"])
                for s in ("PASS", "BLOCK", "INCONCLUSIVE")
            },
            verification={
                "plan": {
                    "protocol": "testos-verification/1",
                    "origin": "local",
                    "plan_ref": key,
                    "target_kind": "python",
                    "objective": "static-assertions",
                    "methods": ["example-replay", "mutation"],
                    "drivers": ["integer-ast"],
                    "metrics": ["return-value"],
                    "observed_only": ["surviving-mutants"],
                },
                "variant": "candidate",
                "gate": result_static["gate"],
                "evidence_ref": report_static.name,
            },
        )
        put(report_static, result_static)
        put(
            directory / f"feedback-{prefix_static}.json",
            {
                "gate": result_static["gate"],
                "report": report_static.name,
                "evidence": result_static["evidence"],
                "retest": ["testos", "review", str(root), "--run", key],
            },
        )
        return result_static, report_static
    if (
        fingerprint(plan) != key
        or plan
        != plan_for(root, inventory, include_pairs=plan.get("method") != "literal-examples/v1")
        or not plan["cases"]
    ):
        raise ValueError("计划为空、输入示例或执行器已变化，请重新审查")
    prefix = uuid4().hex
    report = directory / f"run-{prefix}.json"
    rows: list[Record] = []
    gap = ""
    with tempfile.TemporaryDirectory(prefix="testos-examples-") as tmp:
        work = Path(tmp)
        put(work / "plan.json", plan)
        script = work / "runner.py"
        shutil.copyfile(RUNNER, script)
        if fingerprint(script.read_text(encoding="utf8")) != plan["runner"]:
            raise ValueError("执行器已变化")
        if "relation_runner" in plan:
            script = work / "relations.py"
            shutil.copyfile(PAIR, script)
            if fingerprint(script.read_text(encoding="utf8")) != plan["relation_runner"]:
                raise ValueError("一致性执行器已变化")
        try:
            python = Path(sys.executable)
            if python.name.lower() == "pythonw.exe":
                python = python.with_name("python.exe")
            process = subprocess.run(
                [
                    str(python),
                    "-I",
                    "-X",
                    f"pycache_prefix={work / 'cache'}",
                    "-B",
                    "-S",
                    str(script),
                    str(root),
                    str(work / "plan.json"),
                    str(work / "result.json"),
                ],
                cwd=work,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG"}
                },
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=30,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if process.returncode:
                raise ValueError
            rows = json.loads((work / "result.json").read_text(encoding="utf8"))
            if (
                not isinstance(rows, list)
                or len(rows) != len(plan["cases"])
                or any(
                    not isinstance(r, dict)
                    or r.get("status") not in ("PASS", "BLOCK", "INCONCLUSIVE")
                    for r in rows
                )
            ):
                raise ValueError
        except (OSError, ValueError, RecursionError, subprocess.TimeoutExpired):
            gap = "执行未完成或证据不可用"
            rows = []
    if (
        inventory["snapshot"] != scan(root)["snapshot"]
        or fingerprint(json.loads(path.read_text(encoding="utf8"))) != key
    ):
        gap = "执行期间项目或计划发生变化"
    for case, row in zip(plan["cases"], rows, strict=False):
        if row["status"] == "BLOCK" and case["basis"] in (
            "inferred-boundary",
            "sequence-equivalence",
        ):
            row["status"] = "INCONCLUSIVE"
            row["error"] = "Boundary assumption needs confirmation"
    gate = "INCONCLUSIVE"
    if not gap and rows:
        if any(r["status"] == "BLOCK" for r in rows):
            gate = "BLOCK"
        elif all(r["status"] == "PASS" for r in rows):
            gate = "PASS"
    methods = ["example-replay"] if any(c["basis"] == "example" for c in plan["cases"]) else []
    if "relation_runner" in plan:
        methods.append("metamorphic")
    if any(c["basis"] == "inferred-boundary" for c in plan["cases"]):
        methods.append("boundary")
    view = {
        "plan": {
            "protocol": "testos-verification/1",
            "origin": "local",
            "plan_ref": key,
            "target_kind": "python",
            "objective": "behavior-consistency"
            if "relation_runner" in plan
            else "documented-behavior",
            "methods": methods,
            "drivers": ["python"],
            "metrics": ["return-value"],
            "observed_only": [],
        },
        "variant": "candidate",
        "gate": gate,
        "evidence_ref": report.name,
    }
    records = [{**c, **r} for c, r in zip(plan["cases"], rows, strict=False)]
    result = {
        "gate": gate,
        "gap": gap,
        "verification": view,
        "snapshot": inventory["snapshot"],
        "cases": records,
        "counts": {
            s: sum(r["status"] == s for r in rows) for s in ("PASS", "BLOCK", "INCONCLUSIVE")
        },
    }
    put(report, result)
    feedback = {
        "gate": gate,
        "plan": key,
        "snapshot": inventory["snapshot"],
        "report": report.name,
        "gap": gap,
        "retest": ["testos", "review", str(root), "--run", key],
        "failures": [i for i, c in enumerate(records, 1) if c["status"] != "PASS"],
    }
    put(directory / f"feedback-{prefix}.json", feedback)
    return result, report
