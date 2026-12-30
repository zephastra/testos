"""Local project catalog, report index and impact review. No task execution on open."""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from .project_history import home, publish_pointer
from .project_impact import changes, dependencies, select
from .project_insights import agents, capabilities
from .project_scan import fingerprint, scan
from .project_suite import persist, prepare, prior

if TYPE_CHECKING:
    from .connection import Connection

Record = dict[str, Any]


def read(path: Path) -> Record:
    if path.is_symlink() or path.stat().st_size > 8_000_000:
        raise ValueError("Unavailable evidence")
    data = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    return data


def recent() -> list[Record]:
    folder = home(Path.cwd()).parent
    items = []
    for path in folder.glob("*/center.json"):
        try:
            row = read(path)
            if home(Path(row["root"])) == path.parent:
                items.append({k: row[k] for k in ("root", "time", "snapshot", "project")})
        except (KeyError, ValueError, TypeError, OSError, RecursionError):
            continue
    return sorted(items, key=lambda r: r["time"], reverse=True)


def assets(root: Path, data: Record, files: dict[str, bytes]) -> tuple[list[Record], int]:
    records = []
    errors = 0
    store = home(root)
    for folder in sorted(store.glob("*")):
        if (
            not re.fullmatch("[a-f0-9]{64}", folder.name)
            or folder.is_symlink()
            or not folder.is_dir()
        ):
            continue
        try:
            runtime = (folder / "runtime.json").is_file()
            plan = read(folder / ("runtime.json" if runtime else "plan.json"))
            if fingerprint(plan) != folder.name or plan["project"] != fingerprint(str(root)):
                raise ValueError
            sources = {plan["source"]} if runtime else {c["source"] for c in plan["cases"]}
            tests = (
                {plan["test"]}
                if runtime
                else {c["test_source"] for c in plan["cases"] if "test_source" in c}
            )
            reports = sorted(
                folder.glob("runtime-*.json" if runtime else "run-*.json"),
                key=lambda p: p.stat().st_mtime_ns,
            )
            if not reports:
                continue
            gates = []
            for path in reports:
                report = read(path)
                view = report["verification"]
                if (
                    view["plan"]["plan_ref"] != folder.name
                    or view["evidence_ref"] != path.name
                    or view["gate"] != report["gate"]
                    or report["gate"] not in ("PASS", "BLOCK", "INCONCLUSIVE")
                ):
                    raise ValueError
                gates.append(report["gate"])
            current = (
                all(
                    name in files and hashlib.sha256(files[name]).hexdigest() == value
                    for name, value in plan["files"].items()
                )
                if runtime
                else report["snapshot"] == data["snapshot"]
            )
            records.append(
                dict(
                    plan=folder.name,
                    method=plan["method"],
                    sources=sorted(sources),
                    tests=sorted(tests),
                    runs=len(gates),
                    last=gates[-1],
                    current=current,
                    evidence=str(reports[-1]),
                    counts=report["counts"],
                    previous_failure="BLOCK" in gates,
                    parent=plan.get("parent"),
                    mixed="PASS" in gates and "BLOCK" in gates,
                )
            )
        except (KeyError, TypeError, ValueError, OSError, RecursionError, AttributeError):
            errors += 1
    return records, errors


def selection(
    root: Path,
    files: dict[str, bytes],
    data: Record,
    base: str,
    *,
    revision: tuple[str, list[str], bool] | None = None,
) -> tuple[Record, list[Record], int]:
    """Shared by read-only agent analysis and the approved project suite."""
    edges, unknown = dependencies(files)
    impact = select(data, edges, unknown, *(revision or changes(root, files, base)))
    records, errors = assets(root, data, files)
    past, invalid = prior(root, files, data["snapshot"])
    records.extend(past)
    errors += invalid
    priority: set[str] = set()
    changed_tests: set[str] = set()
    for row in records:
        row["relevant"] = row["previous_failure"] and (
            impact["mode"] == "full"
            or bool(set(impact["affected"]).intersection(row["sources"] + row["tests"]))
        )
        if row["relevant"]:
            priority.update(row["tests"])
            changed_tests.update(row.get("changed_tests", []))
    observed_tests = set()
    for record in records:
        for event in record.get("observed", []):
            trace = event["trace"]
            names = set(trace.get("loaded", []))
            for source, target, _ in trace.get("edges", []):
                names.update((source, target))
            if names.intersection(impact["changed"]) and event["test"] in data["tests"]:
                observed_tests.add(event["test"])
    impact["observed_tests"] = sorted(observed_tests)
    impact["selected"] = sorted(set(impact["selected"]) | observed_tests)
    impact["review_required"] = sorted(changed_tests | (priority - set(files)))
    impact["history_first"] = sorted(priority.intersection(files))
    impact["selected"] = sorted(set(impact["selected"]).union(impact["history_first"]))
    return impact, records, errors


def analyze(
    root: Path, link: "Connection | None" = None, *, base: str = "", regressions: bool = False
) -> Record:
    files: dict[str, bytes] = {}
    data = scan(root, inventory=files)
    from .agent_memory import entries, recommend, review
    from .project_scope import since_pass

    if link and root.resolve() != link.bound_project().resolve():
        raise ValueError("Project binding changed")
    snapshot = entries(link) if link else None
    revision, invalid = since_pass(link, files, snapshot) if link and not base else (None, 0)
    impact, _, errors = selection(root, files, data, base or "HEAD", revision=revision)
    if base and impact["base"] != base:
        raise ValueError("Fetch the requested Git baseline before review")
    errors += invalid
    if errors:
        impact.update(mode="full", selected=sorted(data["tests"]))
        impact["reasons"].append("历史证据不完整")
    # Keep source and test names local. The indexes match sorted inventory order.
    priority = set(impact["history_first"])
    observed = set(impact["observed_tests"])
    selected = set(impact["selected"])
    defects = []
    current_tests: dict[str, tuple[int, bool]] = {}
    history = review(link, snapshot) if link else None
    if link and history:
        memory, _ = history
        indexes = {
            fingerprint([link.pin, name, hashlib.sha256(files[name]).hexdigest()]): (index, name)
            for index, name in enumerate(sorted(data["tests"]), 1)
            if name in files
        }
        for record in memory["project_defects"]:
            if record["id"] in indexes:
                index, name = indexes[record["id"]]
                affected = name in impact["chains"] or name in observed
                current_tests[record["id"]] = (index, affected)
                defects.append(
                    dict(record, test=index, selected=name in selected, affected=affected)
                )
        defects.sort(key=lambda d: not d["affected"])
    rows = []
    for index, name in enumerate(sorted(data["tests"]), 1):
        if name not in selected:
            continue
        chain = impact["chains"].get(name, [])
        rows.append(
            dict(
                test=index,
                dependency_edges=len(chain) - 1 if chain else None,
                prior_failure=name in priority,
                runtime_dependency=name in observed,
            )
        )
    result = dict(
        baseline=base or ("verified_full_pass" if revision else "git_or_full"),
        mode=impact["mode"],
        reasons=impact["reasons"],
        changed=len(impact["changed"]),
        tests=len(data["tests"]),
        selected=len(selected),
        invalid_history=errors,
        previous_failures=len(priority),
        observed=len(observed),
        review_required=len(impact["review_required"]),
        unresolved=len(impact["unknown"]),
        selected_tests=rows[:64],
        defect_review=defects[:64],
        omitted_defects=max(0, len(defects) - 64),
        omitted=max(0, len(rows) - 64),
        execution="NOT_RUN",
        release="UNDECIDED",
    )
    if regressions and link and history:
        result["regression_review"] = recommend(link, result, history, current_tests)
    return result


def suite_inputs(root: Path, data: Record, impact: Record, python: str | None) -> Record:
    """Inputs shared by the catalog view and the execution-time plan rebuild."""
    return dict(
        python_override=python,
        root=str(root),
        snapshot=data["snapshot"],
        limits=data.get("limits", []),
        incomplete=bool(data["skipped"] or data["truncated"]),
        omitted=data.get("omitted", []),
        tests=data["tests"],
        impact=impact,
    )


def rebuild_suite(
    root: Path, files: dict[str, bytes], base: str, python: str | None
) -> tuple[Record, list[str]]:
    """Recheck sources, history and drivers, without publishing a new catalog view."""
    data = scan(root, inventory=files)
    impact, _, _ = selection(root, files, data, base)
    return prepare(suite_inputs(root, data, impact, python), files), impact["history_first"]


def bind_suite(root: Path) -> str:
    root = root.resolve(strict=True)
    plan, _ = rebuild_suite(root, {}, "HEAD", None)
    persist(root, plan)
    return fingerprint(plan)


def inspect(
    root: Path,
    base: str = "HEAD",
    *,
    python: str | None = None,
    inventory: dict[str, bytes] | None = None,
    data: Record | None = None,
) -> Record:
    root = root.resolve(strict=True)
    files = {} if inventory is None else inventory
    if data is None:
        data = scan(root, inventory=files)
    impact, records, errors = selection(root, files, data, base)
    mutants = [m for g in data["mutation"] for m in g["mutants"]]
    report = dict(
        **suite_inputs(root, data, impact, python),
        project=data["project"],
        time=datetime.now(UTC).isoformat(),
        languages=data["languages"],
        tools=data["tools"],
        modules=data["modules"],
        files=data["files"],
        rules=data["rules"],
        cases=len(data["cases"]),
        plans=records,
        invalid_evidence=errors,
        static={"detected": sum(bool(m["detected_by"]) for m in mutants), "total": len(mutants)},
        environment=capabilities(),
        agent_events=agents(root),
        status="REVIEW_ONLY",
    )
    suite = prepare(report, files)
    report["suite"] = {
        "runtime": suite.get("runtime"),
        "drivers": sorted({c["driver"] for c in suite["cases"]}),
        "test_files": sum(len(c.get("tests", [c["test"]])) for c in suite["cases"]),
        "unmatched_node": suite["unmatched_node"],
        "id": fingerprint(suite),
        "path": str(persist(root, suite)),
        "cases": len(suite["cases"]),
        "gaps": suite["gaps"],
    }
    folder = home(root)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"center-{uuid4().hex}.tmp"
    with tmp.open("x", encoding="utf8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    publish_pointer(tmp, folder / "center.json")
    return report


def overview(row: Record) -> str:
    impact = row["impact"]
    mode = "扩大到全部已识别测试" if impact["mode"] == "full" else "优先回归受影响测试"
    plans = row["plans"]
    stats = row["static"]
    score = f"{stats['detected']}/{stats['total']}" if stats["total"] else "暂无可计分样本"
    lines = [
        f"{row['project']}    ·    {', '.join(row['languages'])}    ·    只读分析",
        f"{row['files']} 个文件    {len(row['rules'])} 条候选需求    "
        f"{len(row['tests'])} 个测试文件    {len(plans)} 份有记录的计划",
        f"\n变更影响    {impact['base'][:10] or '未取得基线'}    ·    {mode}",
        f"变更 {len(impact['changed']) if impact['base'] else '未知'}    "
        f"建议运行 {len(impact['selected'])}    "
        f"历史优先 {len(impact['history_first'])}",
        f"历史运行链路关联 {len(impact['observed_tests'])} 个测试文件",
        "，".join(impact["reasons"]),
        *(" → ".join(p) for p in list(impact["chains"].values())[:6]),
        "\n建议测试文件",
        *impact["history_first"][:5],
        *(t for t in impact["selected"][:10] if t not in impact["history_first"]),
        f"\n测试有效性    静态变异检出 {score}    未能核验的记录组 {row['invalid_evidence']}",
        f"可复测 {row['suite']['test_files']} 个文件 · 未覆盖项 {len(row['suite']['gaps'])}",
        f"曾失败且已修改或缺失的测试 {len(impact['review_required'])}",
        "历史记录    仅供复核，未自动执行项目",
    ]
    for item in sorted(plans, key=lambda r: not r["relevant"])[:8]:
        label = "曾阻断" if item["previous_failure"] else "历史"
        state = "对应当前文件" if item["current"] else "文件已变化"
        lines.append(f"{label} · {item['last']} · {state} · {item['method']} · {item['plan'][:10]}")
    lines.append(f"重复结果不一致的记录 {sum(bool(i['mixed']) for i in plans)}")
    lines.extend(row["suite"]["gaps"][:6])
    lines.extend(row["suite"]["drivers"])
    env = row["environment"]
    lines.append("\n本机线索    " + ("、".join(k for k, v in env.items() if v is True) or "未找到"))
    lines.append("已声明的驱动    " + ("、".join(env["plugins"]) or "暂无"))
    for name, event in row["agent_events"].items():
        lines.append(
            f"{name} · Hook 阻断 {event['BLOCK']}，通过 {event['PASS']}，"
            f"请求修复 {event['feedback']}"
        )
    lines.append(f"\n完整分析    {home(Path(row['root'])) / 'center.json'}")
    return "\n".join(line for line in lines if line)
