"""Rebuild scoped history from verified local grants. Derived hints never authorize a run."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from . import agent_kit
from .local_retest import read
from .project_scan import fingerprint

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]


def identity(record: Row) -> str:
    # The candidate and its receipt change after a fix. Criteria and environment stay fixed.
    fields = (
        ("format", "project", "spec", "order", "pins")
        if record["format"] in {"agent-plan/1", "agent-plan/2", "agent-plan/3"}
        else ("format", "criteria")
    )
    return fingerprint({key: record[key] for key in fields})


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
    baseline: dict[str, tuple[float, str]] = {}
    previous: dict[str, Row] = {}
    for session, report, record in completed:
        key = identity(record)
        stages = report.get("stages", [])
        item_report = dict(
            receipt=report["receipt"],
            parent=record["parent"],
            rules=key,
            gate=report["gate"],
            approved=str(session.auth.approved_at),
            methods=session.ticket.get("methods", [record["format"]]),
            category=explain(report)["category"] if report["gate"] != "PASS" else "passed",
        )
        if record["format"] == "agent-plan/3" and item_report["category"] == "recovery_required":
            from .flow_observer import confirmed

            pin = record["pins"]["flow"]
            try:
                if "observer" in pin and confirmed(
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
        runs.append(item_report)
        previous[report["receipt"]] = item_report
    return dict(
        runs=runs,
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
    for asset in reversed(memory["regressions"]):
        if asset["rules"] in seen:
            continue
        seen.add(asset["rules"])
        methods = asset["methods"]
        if "project" in methods and changes["previous_failures"]:
            reason = "prior_project_failure"
        elif changes["mode"] == "full" or changes["unresolved"] or changes["invalid_history"]:
            reason = "uncertain_impact"
        elif "project" in methods and changes["selected"]:
            reason = "changed_dependencies"
        else:
            reason = "no_proven_dependency"
        src = sources[asset["id"]]
        ranked.append(
            dict(
                asset=asset["id"],
                methods=methods,
                reason=reason,
                plan_present=Path(src.ticket["plan"]).is_file(),
            )
        )
    priority = [
        "prior_project_failure",
        "changed_dependencies",
        "uncertain_impact",
        "no_proven_dependency",
    ]
    ranked.sort(key=lambda x: priority.index(x["reason"]))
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
