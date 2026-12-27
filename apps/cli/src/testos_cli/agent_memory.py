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
    return sorted(groups.values(), key=lambda r: (r["state"] != "needs_review", -r["occurrences"]))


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


def review(link: Connection) -> tuple[Row, dict[str, agent_kit.Session]]:
    from .connection import explain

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
            if record["format"] == "agent-plan/5":
                tests = record["pins"]["project"]["suite"]["test_hashes"]
                names = sorted(tests)
                item_report["failed_test_ids"] = sorted(
                    {
                        fingerprint([link.pin, names[i - 1], tests[names[i - 1]]])
                        for failure in stages[0]["failures"]
                        for i in failure["test_indices"]
                    }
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


def recommend(link: Connection, changes: Row) -> Row:
    """Prioritize historical regressions. Missing dependency data never excludes a check."""
    memory, sources = review(link)
    seen: set[str] = set()
    ranked = []
    journey_inventory: dict[str, bytes] | None = None
    for asset in reversed(memory["regressions"]):
        if asset["rules"] in seen:
            continue
        seen.add(asset["rules"])
        methods = asset["methods"]
        src = sources[asset["id"]]
        if src.ticket["format"] == "agent-plan/10":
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
                plan_present=Path(src.ticket["plan"]).is_file(),
            )
        )
    priority = [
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
    ranked.sort(key=lambda x: (not x["reopened"], priority.index(x["reason"])))
    return dict(
        candidates=ranked[:32],
        omitted=max(0, len(ranked) - 32),
        unverified=memory["unverified"],
        next_step="Review a regression asset. Unmapped changes never exclude tests.",
    )


def history(connection: Path | None = None) -> None:
    """Read verified project history, original failures and reusable regression IDs."""
    from .connection import operator

    try:
        report, _ = review(operator(connection))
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
