"""Rebuild scoped history from verified local grants. Derived hints never authorize a run."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from . import agent_kit, journey_history
from .local_retest import read
from .project_scan import fingerprint

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]


def identity(record: Row) -> str:
    # The candidate and its receipt change after a fix. Criteria and environment stay fixed.
    if record["format"] in agent_kit.PLAN_FORMATS:
        return journey_history.criteria(record)
    return fingerprint({key: record[key] for key in ("format", "criteria")})


def load_entry(link: Connection, folder: Path) -> tuple[agent_kit.Session, Row, Row]:
    if (
        folder.parent != link.root
        or not re.fullmatch("[0-9a-f]{64}", folder.name)
        or folder.resolve(strict=True) != folder
    ):
        raise ValueError("Invalid run directory")
    envelope = read(folder / "grant.json")
    session = agent_kit.Session(folder, fingerprint(envelope))
    ticket = session.ticket
    if Path(ticket["plan"]).parent != link.bound_project():
        raise ValueError("Different project")
    if ticket["previous"]:
        previous = Path(ticket["previous"])
        if (
            previous.name != "result"
            or previous.parent.parent != link.root
            or not re.fullmatch("[0-9a-f]{64}", previous.parent.name)
            or previous.resolve(strict=True) != previous
        ):
            raise ValueError("Previous receipt outside this connection")
    report = session.result()
    if session.auth.approved_at is None:
        raise ValueError("Missing approval time")
    if report["state"] != "COMPLETED":
        return session, report, {}
    record = read(session.folder / "approval.json")
    if (
        record["parent"] != ticket["previous_sha"]
        or fingerprint(record) != ticket["plan_pin"]
        or bool(ticket["previous"]) != bool(ticket["previous_sha"])
    ):
        raise ValueError("Unmatched history")
    if any(
        stage["kind"] == "project" and stage["gate"] == "BLOCK"
        for stage in report.get("stages", [])
    ):
        from .agent_plan import project_result

        suite = record["pins"]["project"]["suite"]
        cases = {c["test"]: c for c in suite["cases"]}
        data = project_result(session.folder, report["receipt"], record)
        failed = set()
        for case in data["cases"]:
            if case["status"] != "BLOCK":
                continue
            name = case["test"]
            # A failed grouped runner cannot identify which individual file failed.
            if cases[name].get("tests", [name]) == [name]:
                failed.add(fingerprint([link.pin, name, suite["test_hashes"][name]]))
        report = dict(report, failed_test_ids=sorted(failed))
    return session, report, record


def latency(stage: Row) -> float | None:
    value = stage.get("p95_ms")
    if (
        stage.get("kind") == "load"
        and stage.get("gate") == "PASS"
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value > 0
        and math.isfinite(value)
    ):
        return float(value)
    return None


def failure_patterns(runs: list[Row], assets: list[Row]) -> list[Row]:
    """Group matching approved failures. Only a direct, verified retry can resolve one."""
    verified = {a["failure"]: a["verified_retest"] for a in assets}
    groups: dict[str, Row] = {}
    for run in runs:
        if run["gate"] != "BLOCK":
            continue
        signature = fingerprint([run["rules"], run["location"]])
        item = groups.setdefault(
            signature,
            dict(
                id=signature,
                location=run["location"],
                first=run["receipt"],
                occurrences=0,
                linked_passes=0,
                reopened=0,
            ),
        )
        if item.get("latest_verified_retest"):
            item["reopened"] += 1
        item.update(latest=run["receipt"], latest_verified_retest=verified.get(run["receipt"]))
        item["occurrences"] += 1
        item["linked_passes"] += int(run["receipt"] in verified)
    return sorted(groups.values(), key=lambda item: item["occurrences"], reverse=True)


def location(report: Row) -> Row:
    from .connection import explain

    detail = explain(report)
    output: Row = {
        k: detail[k]
        for k in ("method", "category", "reason", "step", "failed_tables", "first_violation")
        if k in detail
    }
    if "differences" in detail:
        output["columns"] = [row.get("mismatched_columns", []) for row in detail["differences"]]
        output["effect_errors"] = [
            [k for k in ("missing_effects", "unexpected_effects", "wrong_operation") if row.get(k)]
            for row in detail["differences"]
        ]
    if "failed_limits" in detail:
        output["failed_limits"] = detail["failed_limits"]
    if "observations" in detail:
        output["delivery_failures"] = [
            k
            for k in ("duplicates", "late", "failed", "missing", "unexpected")
            if detail["observations"].get(k)
        ]
    if "failed_checks" in report:
        output["checks"] = report["failed_checks"][:32]
    delivery = [
        {
            k: item[k]
            for k in ("index", "sources", "positions", "dependencies", "handoffs")
            if k in item
        }
        for item in detail.get("details", [detail])
        if item.get("method") == "delivery"
    ]
    if delivery:
        output["delivery"] = delivery
    recovery = [
        {k: item[k] for k in ("index", "checkpoints", "extra", "missing", "balances") if k in item}
        for item in detail.get("details", [detail])
        if item.get("method") == "recovery"
    ]
    if recovery:
        output["recovery"] = recovery
    for stage in report.get("stages", []):
        if stage["gate"] != "BLOCK":
            continue
        if stage["kind"] == "api" and "step" in detail:
            output["assertions"] = next(
                (s.get("failures", []) for s in stage["steps"] if s["step"] == detail["step"]), []
            )
        elif stage["kind"] == "contract":
            output["positions"] = stage["failures"]
        elif stage["kind"] == "examples":
            output["cases"] = [f["case"] for f in stage["failures"]]
        elif stage["kind"] == "project":
            output["cases"] = stage["failed_cases"]
    return output


def defect_history(runs: list[Row], assets: list[Row]) -> list[Row]:
    """Recognize the same pinned test across different subsets and subsequent commits."""
    repaired = {a["failure"]: a for a in assets}
    groups: dict[str, Row] = {}
    for run in runs:
        for key in run.get("failed_test_ids", []):
            item = groups.setdefault(
                key, dict(id=key, occurrences=0, first=run["receipt"], reopened=0, verified_fixes=0)
            )
            fix = repaired.get(run["receipt"])
            if item.get("state") == "verified_retest":
                item["reopened"] += 1
            item.update(
                latest=run["receipt"],
                occurrences=item["occurrences"] + 1,
                state="verified_retest" if fix else "needs_review",
            )
            if fix:
                item.update(asset=fix["id"], verified_fixes=item["verified_fixes"] + 1)
            else:
                item.pop("asset", None)
    return sorted(groups.values(), key=lambda r: (r["state"] != "needs_review", -r["occurrences"]))


def rising_costs(runs: list[Row]) -> list[Row]:
    """Only the latest three comparable receipts. Never bridge incomplete evidence."""
    windows: dict[str, list[Row]] = {}
    for run in runs:
        window = windows.setdefault(run["rules"], [])
        if "measurements" not in run or run["gate"] not in ("PASS", "BLOCK"):
            window.clear()
            continue
        window.append(run)
        del window[:-3]
    findings = []
    for rules, window in windows.items():
        if len(window) != 3:
            continue
        for metric in ("p95_ms", "p95_us", "peak_p95_us", "peak_rss_bytes", "rss_growth_bytes"):
            values = [r["measurements"]["metrics"].get(metric) for r in window]
            if all(v is not None for v in values) and values[0] < values[1] < values[2]:
                findings.append(
                    dict(
                        rules=rules,
                        metric=metric,
                        values=values,
                        receipts=[r["receipt"] for r in window],
                        evaluation="OBSERVATION_ONLY",
                    )
                )
    return findings


def quality(runs: list[Row], unverified: int, not_run: int) -> Row:
    """Compare only verified runs under identical criteria. Counts are not a verdict."""
    series: dict[str, list[str]] = {}
    for row in runs:
        series[row["rules"]] = series.pop(row["rules"], [])
        series[row["rules"]].append(row["gate"])
    changes: list[Row] = []
    for rules, gates in series.items():
        if len(gates) < 2:
            continue
        size = min(10, len(gates) // 2)
        current, previous = gates[-size:], gates[-2 * size : -size]
        changes.append(
            dict(
                rules=rules,
                window=size,
                latest=current[-1],
                passes=current.count("PASS"),
                blocks=current.count("BLOCK"),
                inconclusive=size - current.count("PASS") - current.count("BLOCK"),
                block_delta=current.count("BLOCK") - previous.count("BLOCK"),
                last_two=gates[-2:],
            )
        )
    return dict(
        verified=len(runs),
        unverified=unverified,
        not_run=not_run,
        distinct_rules=len(series),
        comparable=len(changes),
        changes=changes,
        evaluation="OBSERVATION_ONLY",
    )


Entries = tuple[list[tuple[agent_kit.Session, Row, Row]], int, int]
History = tuple[Row, dict[str, agent_kit.Session]]


def entries(link: Connection) -> Entries:
    """Each request verifies each receipt once, including unrecognized or missing records."""
    link.bound_project()
    skipped = 0
    missing = 0
    completed = []
    for folder in link.root.iterdir():
        if not re.fullmatch("[0-9a-f]{64}", folder.name):
            continue
        try:
            item = load_entry(link, folder)
            if item[1]["state"] == "COMPLETED":
                completed.append(item)
            elif item[1]["state"] == "CLAIMED_UNKNOWN":
                skipped += 1
            else:
                missing += 1
        except agent_kit.ERRORS:
            skipped += 1
    completed.sort(key=lambda item: str(item[0].auth.approved_at))
    return completed, skipped, missing


def review(link: Connection, snapshot: Entries | None = None) -> History:
    from .connection import explain

    completed, skipped, missing = snapshot or entries(link)
    runs = []
    assets = {}
    regressions: dict[str, agent_kit.Session] = {}
    templates: dict[str, Row] = {}
    baseline: dict[str, tuple[float, str]] = {}
    previous: dict[str, Row] = {}
    journeys: dict[str, Row] = {}
    passing: dict[str, Row] = {}
    versions: dict[str, Row] = {}
    for session, report, record in completed:
        key = identity(record)
        stages = report.get("stages", [])
        item_report = dict(
            receipt=report["receipt"],
            parent=record["parent"],
            rules=key,
            gate=report["gate"],
            approved=str(session.auth.approved_at),
            methods=(
                [record["criteria"]["plan"]["kind"] + "_trace"]
                if record["format"] == "trace-check/1"
                else session.ticket.get("methods", [record["format"]])
            ),
            category=explain(report)["category"] if report["gate"] != "PASS" else "passed",
        )
        if record["format"] == "check-pack/1":
            item_report["pack"] = record["criteria"]["plan"]["asset"]
            anchors = {r["index"]: r.get("anchor") for r in record["criteria"]["rules"]}
            item_report["checks"] = {
                str(c["index"]): dict(
                    **record["subject"][str(c["index"])],
                    gate=c["gate"],
                    anchor=anchors.get(c["index"]),
                )
                for c in report["pack"]
            }
        if record["format"] == "agent-plan/10":
            point = journey_history.point(record, report)
            item_report["revision"] = point["revision"]
            if key in passing:
                item_report["behavior"] = journey_history.compare(passing[key], point)
            if record["parent"] in journeys:
                item_report["retest_delta"] = journey_history.compare(
                    journeys[record["parent"]], point
                )
            if report["gate"] == "PASS" and point["recovery"] in ("UNCHANGED", "RESTORED"):
                passing.setdefault(key, point)
            journeys[report["receipt"]] = point
        if report["gate"] == "BLOCK":
            item_report["location"] = location(report)
            detail = explain(report)
            if isinstance(detail.get("checks"), dict):
                item_report["independent_checks"] = detail["checks"]
            if "failed_test_ids" in report:
                item_report["failed_test_ids"] = report["failed_test_ids"]
                if item_report["failed_test_ids"]:
                    item_report["location"]["failed_tests"] = fingerprint(
                        item_report["failed_test_ids"]
                    )
        if (
            record["format"] in ("agent-plan/3", "agent-plan/10")
            and item_report["category"] == "recovery_required"
        ):
            from .flow_observer import confirmed

            pin = record["pins"]["flow"]
            try:
                if ("observer" in pin or "guard" in pin) and confirmed(
                    link.project, pin, read(session.folder / "flow.json")["run"]
                ):
                    item_report["external_recovery_confirmed"] = True
            except agent_kit.ERRORS:
                skipped += 1
        for stage in stages:
            duration = latency(stage)
            if duration is not None:
                item_report["p95_ms"] = duration
                if key in baseline:
                    first, receipt = baseline[key]
                    item_report["latency_comparison"] = dict(
                        baseline=receipt,
                        delta_percent=round(100 * (duration - first) / first, 2),
                        evaluation="OBSERVATION_ONLY",
                    )
                else:
                    baseline[key] = (duration, report["receipt"])
        parent = previous.get(record["parent"])
        if (
            parent
            and parent["rules"] == key
            and parent["gate"] == "BLOCK"
            and report["gate"] == "PASS"
            and (
                parent["category"] != "recovery_required"
                or parent.get("external_recovery_confirmed")
            )
            and all(
                s["gate"] == "PASS" and s.get("recovery") in (None, "UNCHANGED", "RESTORED")
                for s in stages
            )
        ):
            ident = fingerprint([link.pin, key, parent["receipt"], report["receipt"]])
            assets[ident] = dict(
                id=ident,
                rules=key,
                failure=parent["receipt"],
                verified_retest=report["receipt"],
                methods=item_report["methods"],
            )
            regressions[ident] = session
        if report["gate"] == "PASS" and record["format"] in agent_kit.PLAN_FORMATS:
            templates[key] = dict(
                id=fingerprint([link.pin, key, report["receipt"]]),
                session=session.root.name,
                receipt=report["receipt"],
                methods=item_report["methods"],
            )
        trace = report.get("trace", {})
        metrics = {
            name: trace[name]
            for name in (
                "p95_us",
                "peak_rss_bytes",
                "peak_p95_us",
                "longest_high_ms",
                "slow_streak",
                "worst_error_um",
                "rss_growth_bytes",
                "thread_growth",
                "handle_growth",
                "final_error_squared_mm",
                "final_error_um",
                "contacts",
                "duplicates",
            )
            if type(trace.get(name)) is int
        }
        if "p95_ms" in item_report:
            metrics["p95_ms"] = item_report["p95_ms"]
        if metrics and report["gate"] in ("PASS", "BLOCK") and trace.get("complete", True):
            observation: Row = dict(receipt=report["receipt"], metrics=metrics, gate=report["gate"])
            if key in versions:
                origin = versions[key]
                observation.update(
                    baseline=origin["receipt"],
                    delta={
                        k: v - origin["metrics"][k]
                        for k, v in metrics.items()
                        if k in origin["metrics"]
                    },
                )
            elif report["gate"] == "PASS":
                versions[key] = observation
            item_report["measurements"] = dict(**observation, evaluation="OBSERVATION_ONLY")
        runs.append(item_report)
        previous[report["receipt"]] = item_report
    latest = {r["rules"]: r for r in runs}
    for asset in assets.values():
        run = latest[asset["rules"]]
        asset["latest_gate"] = run["gate"]
        asset["latest_receipt"] = run["receipt"]
        asset["reopened"] = run["gate"] == "BLOCK" and run.get("location") == previous[
            asset["failure"]
        ].get("location")
    return dict(
        quality=quality(runs, skipped, missing),
        rising_costs=[] if skipped else rising_costs(runs),
        trends=[dict(rules=r["rules"], **r["measurements"]) for r in runs if "measurements" in r],
        runs=runs,
        behavior_baselines=[
            dict(rules=k, receipt=v["receipt"], revision=v["revision"]) for k, v in passing.items()
        ],
        templates=list(templates.values()),
        project_defects=defect_history(runs, list(assets.values())),
        failure_patterns=failure_patterns(runs, list(assets.values())),
        regressions=list(assets.values()),
        unverified=skipped,
        not_run=missing,
        execution="NOT_RUN",
        release="UNDECIDED",
    ), regressions


def recommend(
    link: Connection,
    changes: Row,
    history: History | None = None,
    current_tests: dict[str, tuple[int, bool]] | None = None,
) -> Row:
    """Prioritize historical regressions. Missing dependency data never excludes a check."""
    memory, sources = history or review(link)
    failures = {r["receipt"]: r.get("failed_test_ids", []) for r in memory["runs"]}
    seen: set[tuple[str, tuple[str, ...]]] = set()
    ranked = []
    journey_inventory: dict[str, bytes] | None = None
    for asset in reversed(memory["regressions"]):
        failed = failures[asset["failure"]]
        key = (asset["rules"], tuple(failed))
        if key in seen:
            continue
        seen.add(key)
        methods = asset["methods"]
        src = sources[asset["id"]]
        matched: list[int] = []
        if failed and current_tests is not None:
            # Never reuse a test by position alone. Positions can move across commits.
            matched = sorted(
                current_tests[k][0] for k in failed if k in current_tests and current_tests[k][1]
            )
            if any(k not in current_tests for k in failed):
                reason = "scope_changed"
            elif matched:
                reason = "changed_failed_test"
            elif changes["mode"] == "full" or changes["unresolved"] or changes["invalid_history"]:
                reason = "uncertain_impact"
            else:
                reason = "no_proven_dependency"
        elif src.ticket["format"] == "agent-plan/10":
            import hashlib

            from .flow_draft import contract
            from .journey import Basis, implementation, scope
            from .project_scan import scan

            original = read(src.folder / "approval.json")
            basis = Basis.model_validate(original["spec"]["journey"])
            try:
                if journey_inventory is None:
                    journey_inventory = {}
                    scan(link.bound_project(), inventory=journey_inventory)
                if (
                    hashlib.sha256(journey_inventory[basis.document]).hexdigest() != basis.sha
                    or contract(link.bound_project())[0] != original["spec"]["sequence"]["contract"]
                    or scope(link.bound_project(), basis) != original["pins"]["journey"]
                ):
                    reason = "scope_changed"
                elif implementation(journey_inventory, basis) != original["subject"].get(
                    "journey", {}
                ):
                    reason = "changed_journey_source"
                else:
                    reason = "uncertain_impact" if not basis.sources else "no_proven_dependency"
            except (*agent_kit.ERRORS, ImportError, AttributeError, IndexError):
                reason = "scope_changed"
        elif src.ticket["format"] == "check-pack/1":
            from . import check_pack

            try:
                original = read(src.folder / "approval.json")
                live = check_pack.perform(Path(src.ticket["plan"]), src.folder, None, None, None)
                if original["criteria"] != live["criteria"]:
                    reason = "scope_changed"
                elif original["subject"] != live["subject"]:
                    reason = "changed_check_inputs"
                else:
                    reason = "no_proven_dependency"
            except agent_kit.ERRORS:
                reason = "scope_changed"
        elif src.ticket["format"] == "trace-check/1":
            from .trace_check import perform

            try:
                original = read(src.folder / "approval.json")
                live = perform(Path(src.ticket["plan"]), src.folder, None, None, None)
                if original["criteria"] != live["criteria"]:
                    reason = "scope_changed"
                elif original["subject"] != live["subject"]:
                    reason = "changed_trace"
                else:
                    reason = "no_proven_dependency"
            except agent_kit.ERRORS:
                reason = "scope_changed"
        elif "contract" in methods:
            from .rule_check import Rule, bind

            try:
                original = read(src.folder / "approval.json")
                spec = Rule.model_validate(original["spec"]["contract"])
                current, subject, _ = bind(link.bound_project(), spec)
                if original["pins"]["contract"] != current:
                    reason = "scope_changed"
                elif original["subject"]["contract"] != subject:
                    reason = "changed_rule_target"
                else:
                    reason = "no_proven_dependency"
            except (*agent_kit.ERRORS, ImportError):
                reason = "scope_changed"
        elif "project" in methods and changes["previous_failures"]:
            reason = "prior_project_failure"
        elif changes["mode"] == "full" or changes["unresolved"] or changes["invalid_history"]:
            reason = "uncertain_impact"
        elif "project" in methods and changes["selected"]:
            reason = "changed_dependencies"
        else:
            reason = "no_proven_dependency"
        ranked.append(
            dict(
                asset=asset["id"],
                methods=methods,
                reason=reason,
                reopened=asset["reopened"],
                **(dict(matched_tests=matched) if matched else {}),
                plan_present=Path(src.ticket["plan"]).is_file(),
            )
        )
    priority = [
        "changed_failed_test",
        "changed_check_inputs",
        "changed_journey_source",
        "changed_rule_target",
        "changed_trace",
        "scope_changed",
        "prior_project_failure",
        "changed_dependencies",
        "uncertain_impact",
        "no_proven_dependency",
    ]
    ranked.sort(
        key=lambda x: (
            x["reason"] != "changed_failed_test",
            not x["reopened"],
            priority.index(x["reason"]),
        )
    )
    return dict(
        candidates=ranked[:32],
        omitted=max(0, len(ranked) - 32),
        unverified=memory["unverified"],
        next_step="Review a regression asset. Unmapped changes never exclude tests.",
    )


def history_html(report: Row) -> str:
    """Static local view. Only show selected metadata from verified receipts."""
    from html import escape

    def label(value: object) -> str:
        return escape(str(value))

    runs = report["runs"]
    known = {r["receipt"] for r in runs}
    fixes = {a["failure"]: a["verified_retest"] for a in report["regressions"]}

    def reference(digest: str) -> str:
        if digest not in known:
            return "原始记录未核验"
        return f'<a href="#r-{label(digest)}">{label(digest[:12])}</a>'

    def row(r: Row) -> str:
        gate = r["gate"]
        theme = {"PASS": "ok", "BLOCK": "bad"}.get(gate, "warn")
        receipt = r["receipt"]
        origin = r.get("parent")
        trail = f"复测自 {reference(origin)}" if origin else "首次执行"
        if receipt in fixes:
            trail += " · 同规则复测通过 " + reference(fixes[receipt])
        elif gate == "BLOCK":
            trail += " · 未核实修复"
        loc = r.get("location", {})
        cases = loc.get("cases", [])
        diagnostic = label(r["category"])
        if loc.get("step"):
            diagnostic += " · 第 " + label(loc["step"]) + " 步"
        checks = r.get("independent_checks", {})
        if checks.get("http_statuses"):
            diagnostic += " · HTTP " + label(", ".join(map(str, checks["http_statuses"])))
        if r["category"] == "recovery_required":
            diagnostic += " · 请先恢复测试环境并核对初始状态"
        elif loc.get("failed_tables"):
            diagnostic += " · 数据不符，表序号 " + label(", ".join(map(str, loc["failed_tables"])))
            diagnostic += " · 请核对事务提交和字段映射，保留原预期后复测"
        if cases:
            diagnostic += " · 用例 " + label(", ".join(map(str, cases)))
        return (
            f'<article id="r-{label(receipt)}"><strong class="{theme}">{label(gate)}</strong>'
            f"<div><b>{label(' / '.join(r['methods']))}</b> · {diagnostic}<p>{trail}</p>"
            f"<details><summary>回执 {label(receipt[:12])}</summary>"
            f"<code>{label(receipt)}</code><p>规则指纹</p><code>{label(r['rules'])}</code>"
            f"</details></div><time>{label(r['approved'])}</time></article>"
        )

    patterns = report["failure_patterns"]
    issues = "".join(
        f"<li>{label(p['location'].get('category', 'unknown'))} · 出现 {p['occurrences']} 次"
        f" · 再次出现 {p['reopened']} 次 · 最近失败 {reference(p['latest'])} · "
        + (
            "关联复测 " + reference(p["latest_verified_retest"])
            if p["latest_verified_retest"]
            else "未核实修复"
        )
        + "</li>"
        for p in patterns
    )
    trends = "".join(
        f"<li>{label(t['metric'])} · {label(' → '.join(map(str, t['values'])))} · "
        + " / ".join(reference(ref) for ref in t["receipts"])
        + "</li>"
        for t in report.get("rising_costs", [])
    )
    alerts = (
        ("<h2>同规则最近三次连续上升</h2><p>仅供排查，不改变测试结论。</p><ul>" + trends + "</ul>")
        if trends
        else ""
    )
    timeline = "".join(row(r) for r in reversed(runs))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>TestOS · 测试历史</title><style>
:root{{color-scheme:light dark;--bg:#f5f7fb;--ink:#17243b;--sub:#53637c;--line:#cdd8eb;
--accent:#4244bf;--ok:#007650;--bad:#ab233c;--warn:#945500}}
@media(prefers-color-scheme:dark){{:root{{--bg:#101520;--ink:#eef3ff;--sub:#a5b5d1;
--line:#364158;--accent:#acb5ff;--ok:#64dfb8;--bad:#ff92a0;--warn:#ffca7d}}}}
body{{max-width:1060px;margin:auto;padding:4vw;color:var(--ink);background:var(--bg);
font:16px/1.65 system-ui,sans-serif;overflow-wrap:anywhere}}
header,a,summary{{color:var(--accent)}}header{{font-weight:700;letter-spacing:.13em}}
h2{{font-size:1.15rem;margin-top:2em}}p,time{{color:var(--sub);margin:.3em 0}}
time,details{{font-size:.87rem}}summary{{cursor:pointer}}ul{{padding-left:1.3em}}
article{{display:grid;grid-template-columns:10em 1fr auto;gap:1em;
border-top:1px solid var(--line);padding:1.3em 0}}article:target{{outline:2px solid var(--accent)}}
.ok{{color:var(--ok)}}.bad{{color:var(--bad)}}.warn{{color:var(--warn)}}
@media(max-width:800px){{article{{grid-template-columns:minmax(0,1fr);gap:.3em}}}}
</style><body><header>TestOS / 本地报告</header><h1>测试历史</h1>
已核验 {len(runs)} · 未核验 {report["unverified"]} · 未执行 {report["not_run"]}
<p>仅展示已核验的运行。时间为批准时间。历史统计不决定发布。</p>
{alerts}<h2>历史失败 · {len(patterns)} 组</h2>
<ul>{issues or "<li>已核验记录中暂无阻断。</li>"}</ul>
<h2>运行与复测</h2>{timeline or "<p>暂无可展示的回执。</p>"}</body></html>"""


def history(
    connection: Path | None = None, project: Path | None = None, html: Path | None = None
) -> None:
    """Read verified history. Optionally create a new, offline HTML file."""
    from .connection import selected

    try:
        report, _ = review(selected(connection, project))
        if html is not None:
            path = html.absolute()
            if path.suffix.lower() != ".html" or path.resolve() != path:
                raise ValueError("Use a new HTML file without redirects")
            page = history_html(report)
            with path.open("x", encoding="utf8") as stream:
                stream.write(page)
        typer.echo(json.dumps(report))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter("Check the local connection and its receipts.") from exc


def regression(
    asset: str, connection: Path | None = None, approve: str | None = None, confirm: bool = False
) -> None:
    """Re-verify both receipts and preview the frozen test. Requires a new human grant."""
    from .connection import operator, publish

    try:
        link = operator(connection)
        _, assets = review(link)
        source = assets[asset]
        typer.echo(json.dumps(publish(link, None, True, approve, confirm, source=source)))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check regression ID, original evidence, plan and approval."
        ) from exc
