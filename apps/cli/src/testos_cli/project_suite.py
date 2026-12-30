"""Reviewed local suites. Reuse the mutation runner's disposable copy and proof checks."""

import hashlib
import json
import re
import sys
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from uuid import uuid4

from . import native_project, observations, runtime_review
from .engine_store import node_selection, selected_node
from .project_history import home
from .project_scan import SUITE_CONFIG, fingerprint, scan, suite_options

Record = dict[str, Any]
NODE_SUFFIXES = runtime_review.SUFFIXES - {".py"}

# A test directory also contains setup files and fixtures. Do not schedule those
# or a different framework's specs as standalone Node test programs.
NODE_IMPORT = re.compile(rb"""\b(?:from\s*|(?:import|require)\s*\(\s*)['"]node:test['"]""")


def prepare(row: Record, files: dict[str, bytes]) -> Record:
    impact = row["impact"]
    graph = impact["dependencies"]
    gaps = []
    unmatched_node = 0
    cases: list[Record] = []
    selected = set(impact["selected"])
    node_pin = (
        node_selection()[1] if any(Path(t).suffix in NODE_SUFFIXES for t in selected) else None
    )
    options = suite_options(files[SUITE_CONFIG]) if SUITE_CONFIG in files else {}
    for name in sorted(set(options) - set(row["tests"])):
        gaps.append("未识别配置的测试入口 · " + name)
    native = native_project.django_plan(files, selected)
    if native:
        if selected.intersection(options):
            raise ValueError("Django 组使用独立资源与时限，不能应用单文件配置")
        if any(re.search(rb"(?m)^(?:async )?def test", files[t]) for t in native["tests"]):
            gaps.append("Django 运行器不采集模块级 pytest 函数，需另行核验")
        cases.append(native)
        selected = set()
    for test in sorted(selected, key=lambda t: (t not in impact["history_first"], t)):
        ext = Path(test).suffix
        driver = "pytest" if ext == ".py" else "node:test" if ext in NODE_SUFFIXES else None
        if not driver or test not in files or test.startswith("-") or "::" in test:
            gaps.append(test)
            continue
        if driver == "node:test" and not NODE_IMPORT.search(files[test]):
            unmatched_node += 1
            gaps.append("未确认 node:test 入口 · " + test)
            continue
        if test.endswith(("/__init__.py", "/conftest.py")):
            continue
        settings = options.get(test, {})
        resources = sorted(set(settings.get("files", [])))
        missing = set(resources) - files.keys()
        if missing:
            gaps.append(test + " · 缺少或未允许的资源 · " + ", ".join(sorted(missing)))
            continue
        deps = {test, *resources}
        stack = sorted(deps)
        while stack:
            name = stack.pop()
            links = set(graph.get(name, []))
            if driver == "pytest":
                links.update(
                    (p / "__init__.py").as_posix()
                    for p in Path(name).parents
                    if (p / "__init__.py").as_posix() in files
                )
            stack.extend(links - deps)
            deps.update(links)
        if len(deps) > 150 or sum(len(files[d]) for d in deps) > 5_000_000:
            gaps.append(test)
            continue
        cases.append(
            {
                "test": test,
                "driver": driver,
                "managed_node": node_pin if driver == "node:test" else None,
                "files": sorted(deps),
                "resources": resources,
                "timeout_seconds": settings.get("timeout_seconds", 15),
            }
        )
    gaps.extend("历史测试变化，需要复核 " + t for t in impact["review_required"])
    if row["incomplete"]:
        gaps.extend(row.get("limits") or ["扫描未覆盖所有文件"])
        gaps.extend("未读取或无法解析 · " + name for name in row.get("omitted", [])[:10])
    if not cases and not row["tests"]:
        gaps.append("未识别到测试入口，请检查源码包是否包含 tests 目录")
    if any(p.endswith("conftest.py") for p in files):
        gaps.append("未加载项目 conftest.py")
    runtime = (
        native_project.environment(Path(row["root"]), row.get("python_override"))
        if any(c["driver"] in {"pytest", "django"} for c in cases)
        else None
    )
    return {
        "runtime": runtime,
        "method": "selected-tests/v2",
        "observe": True,
        "project": fingerprint(row["root"]),
        "base": impact["base"],
        "snapshot": row["snapshot"],
        "cases": sorted(cases, key=lambda c: c["test"]),
        "unmatched_node": unmatched_node,
        "test_hashes": {
            t: hashlib.sha256(files[t]).hexdigest() for t in row["tests"] if t in files
        },
        "gaps": gaps,
        "runner": fingerprint(
            [
                Path(p).read_text(encoding="utf8")
                for p in (
                    __file__,
                    runtime_review.__file__,
                    observations.__file__,
                    native_project.__file__,
                )
            ]
        ),
        "repetitions": 2,
    }


def persist(root: Path, plan: Record) -> Path:
    path = home(root) / "suites" / fingerprint(plan) / "plan.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        with path.open("x", encoding="utf8") as stream:
            json.dump(plan, stream, ensure_ascii=False, indent=2)
    if json.loads(path.read_text(encoding="utf8")) != plan:
        raise ValueError("计划已被修改")
    return path


def execute(
    root: Path, key: str, *, progress: Callable[[Record], None] | None = None
) -> tuple[Record, Path]:
    from .project_center import rebuild_suite

    root = root.resolve(strict=True)
    if len(key) != 64 or set(key) - set("0123456789abcdef"):
        raise ValueError("需要完整计划编号")
    directory = home(root) / "suites" / key
    plan = json.loads((directory / "plan.json").read_text(encoding="utf8"))
    if fingerprint(plan) != key or not plan["cases"]:
        raise ValueError("空计划或计划已变化")
    files: dict[str, bytes] = {}
    runtime = plan.get("runtime") or {}
    if "focus" in plan:
        from .project_scope import Focus, build

        current = build(root, Focus.model_validate(plan["focus"]), files)
        priority: list[str] = []
    else:
        current, priority = rebuild_suite(
            root, files, plan["base"] or "HEAD", runtime.get("override")
        )
    if current != plan:
        raise ValueError("文件、选择范围或执行器已变化，请重新审查")
    outcomes: list[Record] = []
    for c in sorted(plan["cases"], key=lambda c: c["test"] not in priority):
        test = c["test"]
        driver = c["driver"]
        command = {
            "python": runtime.get("python"),
            "observe": True,
            "source": test,
            "test": test,
            "driver": driver,
            "managed_node": c.get("managed_node"),
            "supplement": None,
            "timeout_seconds": c.get("timeout_seconds", 15),
        }
        local = {n: files[n] for n in c["files"]}
        runs = []
        for repetition in range(plan["repetitions"]):
            if progress:
                progress(
                    dict(
                        total=len(plan["cases"]) * plan["repetitions"],
                        done=len(outcomes) * plan["repetitions"] + repetition,
                        test=test,
                        driver=driver,
                        round=repetition + 1,
                        results=[dict(test=o["test"], status=o["status"]) for o in outcomes],
                    )
                )
            if driver == "django":
                runs.append(native_project.django_trial(c, local, runtime["python"]))
            elif (
                driver == "pytest"
                and runtime.get("python") == sys.executable
                and not find_spec("pytest")
            ):
                runs.append({"status": "NO_PYTEST"})
            else:
                result = runtime_review.trial(command, local, None)
                if result["status"] == "TIMEOUT":
                    result["reason"] = f"执行超过 {command['timeout_seconds']} 秒，未获得完整证据"
                runs.append(result)
        stable = {k: v for k, v in runs[0].items() if k != "observed"} == {
            k: v for k, v in runs[-1].items() if k != "observed"
        }
        status = (
            {"PASS": "PASS", "ASSERTION": "BLOCK"}.get(runs[0]["status"], "INCONCLUSIVE")
            if stable
            else "INCONCLUSIVE"
        )
        outcomes.append(
            dict(
                test=test,
                tests=c.get("tests", [test]),
                driver=driver,
                status=status,
                unstable=not stable,
                runs=runs,
            )
        )
    changed = (
        bool(runtime and native_project.environment(root, runtime.get("override")) != runtime)
        or scan(root)["snapshot"] != plan["snapshot"]
        or fingerprint(json.loads((directory / "plan.json").read_text(encoding="utf8"))) != key
    )
    counts = {s: sum(r["status"] == s for r in outcomes) for s in ("BLOCK", "PASS", "INCONCLUSIVE")}
    gate = (
        "INCONCLUSIVE"
        if changed
        else "BLOCK"
        if counts["BLOCK"]
        else "INCONCLUSIVE"
        if counts["INCONCLUSIVE"] or plan["gaps"]
        else "PASS"
    )
    path = directory / f"run-{uuid4().hex}.json"
    result = {
        "plan": key,
        "snapshot": plan["snapshot"],
        "report": path.name,
        "gate": gate,
        "counts": counts,
        "changed": changed,
        "cases": outcomes,
        "gaps": plan["gaps"],
        "environment": {
            "python": sys.version.split()[0],
            "node": bool(selected_node())
            if any(c["driver"] == "node:test" for c in outcomes)
            else None,
            "copies": "temporary per run",
        },
        "verification": {
            "plan": {
                "protocol": "testos-verification/1",
                "origin": "local",
                "plan_ref": key,
                "target_kind": "project",
                "objective": "selected-tests",
                "methods": ["regression", "repeat"],
                "drivers": sorted({c["driver"] for c in plan["cases"]}),
                "metrics": ["assertions", "repeatability"],
                "observed_only": ["runtime-dependencies"],
            },
            "variant": "candidate",
            "gate": gate,
            "evidence_ref": path.name,
        },
    }
    with path.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    return result, path


def prior(root: Path, files: dict[str, bytes], snapshot: str) -> tuple[list[Record], int]:
    records = []
    errors = 0
    for path in (home(root) / "suites").glob("*/run-*.json"):
        try:
            report = json.loads(path.read_text(encoding="utf8"))
            plan = json.loads((path.parent / "plan.json").read_text(encoding="utf8"))
            if (
                report["plan"] != path.parent.name
                or fingerprint(plan) != report["plan"]
                or plan["project"] != fingerprint(str(root))
                or report["report"] != path.name
                or report["snapshot"] != plan["snapshot"]
                or sorted(c["test"] for c in report["cases"])
                != sorted(c["test"] for c in plan["cases"])
            ):
                raise ValueError
            failures = {
                c["test"]
                for c in report["cases"]
                if c["status"] == "BLOCK" and not report["changed"]
            }

            def expanded(names: set[str], plan: Record = plan) -> set[str]:
                return {
                    n
                    for c in plan["cases"]
                    if c["test"] in names
                    for n in c.get("tests", [c["test"]])
                }

            failures = expanded(failures)
            tests = failures or expanded({c["test"] for c in report["cases"]})
            sources = {
                s for c in plan["cases"] if c["test"] in tests for s in c["files"] if s in files
            }
            records.append(
                dict(
                    plan=report["plan"],
                    method=plan["method"],
                    sources=sorted(sources),
                    tests=sorted(tests),
                    runs=1,
                    last=report["gate"],
                    current=snapshot == plan["snapshot"] and not report["changed"],
                    evidence=str(path),
                    counts=report["counts"],
                    previous_failure=bool(failures),
                    changed_tests=[
                        t
                        for t in failures
                        if t not in files
                        or hashlib.sha256(files[t]).hexdigest()
                        != plan.get("test_hashes", {}).get(t)
                    ],
                    observed=[
                        {"test": c["test"], "trace": run["observed"]}
                        for c in report["cases"]
                        for run in c["runs"][:1]
                        if run.get("observed") and not report["changed"]
                    ],
                    mixed=any(c["unstable"] for c in report["cases"]),
                )
            )
        except (KeyError, TypeError, ValueError, OSError, RecursionError):
            errors += 1
    return records, errors


def checked_suite(root: Path, key: str) -> Record:
    if len(key) != 64 or set(key) - set("0123456789abcdef"):
        raise ValueError("Invalid suite ID")
    path = home(root) / "suites" / key / "plan.json"
    plan: Record = json.loads(path.read_text(encoding="utf8"))
    if (
        fingerprint(plan) != key
        or plan["project"] != fingerprint(str(root.resolve()))
        or not plan["cases"]
    ):
        raise ValueError("Invalid suite")
    return plan


def suite_latest(root: Path, key: str) -> Record:
    """Read-only handoff. Never execute tests from a Stop hook."""
    pending = {
        "gate": "INCONCLUSIVE",
        "gap": "Review selected tests and replay the current project.",
    }
    try:
        plan = checked_suite(root, key)
        snapshot = scan(root)["snapshot"]
        if plan.get("method") != "selected-tests/v2" or plan["runner"] != fingerprint(
            [
                Path(p).read_text(encoding="utf8")
                for p in (
                    __file__,
                    runtime_review.__file__,
                    observations.__file__,
                    native_project.__file__,
                )
            ]
        ):
            return pending
        runtime = plan.get("runtime")
        if runtime and runtime != native_project.environment(root, runtime.get("override")):
            return pending
        candidates = []
        for report_path in (home(root) / "suites").glob("*/run-*.json"):
            current = checked_suite(root, report_path.parent.name)
            if current["snapshot"] != snapshot:
                continue
            if any(
                current[field] != plan[field]
                for field in (
                    "method",
                    "runner",
                    "runtime",
                    "test_hashes",
                    "cases",
                    "base",
                    "gaps",
                    "repetitions",
                )
            ):
                continue
            item = json.loads(report_path.read_text(encoding="utf8"))
            if (
                item["snapshot"] != snapshot
                or item["changed"]
                or item["report"] != report_path.name
                or item["plan"] != report_path.parent.name
            ):
                return pending
            if item["verification"]["gate"] != item["gate"] or item["gate"] not in (
                "BLOCK",
                "PASS",
                "INCONCLUSIVE",
            ):
                return pending
            candidates.append((report_path.stat().st_mtime_ns, report_path.name, item))
        if not candidates:
            return pending
        _, _, latest = max(candidates, key=lambda t: t[:2])
        return {
            "gate": latest["gate"],
            "evidence": {
                "criterion": "已审查的项目回归文件",
                "suite_plan": key,
                "checked_revision": latest["plan"],
                "report": latest["report"],
                "counts": latest["counts"],
                "failed_indices": [
                    i for i, c in enumerate(latest["cases"], 1) if c["status"] == "BLOCK"
                ],
            },
        }
    except (ValueError, TypeError, OSError, KeyError, RecursionError):
        return pending
