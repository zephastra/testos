"""Operator-issued, project-scoped stdio profiles. A role only removes capabilities."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from . import agent_profiles
from .project_scan import fingerprint
from .state_check import ERRORS

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]
REVIEW_LIMIT = 8
TOOLS = {
    "planner": {"inspect_project", "analyze_changes", "list_capabilities", "propose_test_plan"},
    "runner": {"inspect_test", "run_test", "test_result"},
    "repair": {"test_result", "analyze_changes", "propose_retest"},
    "reviewer": {"inspect_test", "test_result"},
}


def binding(link: Connection, role: str) -> str:
    if role not in TOOLS:
        raise ValueError("Unknown role")
    current = link.active()
    if role != "planner" and current is None:
        raise ValueError("No active approval")
    return fingerprint([role, link.pin, current.grant if current else None])


def validate(link: Connection, role: str, scope: str) -> None:
    if not scope or binding(link, role) != scope:
        raise ValueError("Stale handoff")


def brief(link: Connection) -> Row:
    current = link.active()
    report = link.result()
    status = report["state"]
    result: Row = dict(
        format="agent-handoff/1",
        state=status,
        execution="NOT_RUN",
        release="UNDECIDED",
        allowed_tools={k: sorted(v) for k, v in TOOLS.items()},
    )
    if not current:
        return dict(result, next_role="planner", next_tool="inspect_project")
    result["plan"] = current.ticket["plan_pin"]
    if status == "AVAILABLE":
        return dict(result, next_role="runner", next_tool="inspect_test")
    if status != "COMPLETED":
        if status == "CLAIMED_UNKNOWN":
            result.update(
                checkpoint=report.get("checkpoint", "awaiting_receipt"),
                replay_allowed=False,
            )
        return dict(result, next_role="operator", next_tool=None)
    result.update(
        receipt=report["receipt"], gate=report["gate"], parent=current.ticket["previous_sha"]
    )
    if "previous_result" in report:
        result["previous_result"] = report["previous_result"]
    if report["gate"] == "PASS":
        return dict(result, next_role="reviewer", next_tool="test_result")
    retest = link.propose_retest()
    result["recovery_required"] = retest["state"] == "RECOVERY_REQUIRED"
    return dict(
        result,
        next_role="repair" if report["gate"] == "BLOCK" else "reviewer",
        next_tool="test_result",
        retest_state=retest["state"],
    )


def project_counts(data: Row) -> Row:
    """Count cases once, only when both executions agree on the suite and failures."""
    counts = dict(tests=0, failed=0, unverified_groups=0)
    for case in data["cases"]:
        runs = case["runs"]
        if len(runs) == 2 and not case["unstable"] and not data["changed"]:
            first, second = runs
            status = {"PASS": "PASS", "BLOCK": "ASSERTION"}.get(case["status"])
            total, failed = first.get("tests"), first.get("failed")
            if (
                status
                and first["status"] == second["status"] == status
                and re.fullmatch("[0-9a-f]{64}", first.get("suite", ""))
                and type(total) is int
                and total > 0
                and isinstance(failed, list)
                and len(failed) <= total
                and bool(failed) == (status == "ASSERTION")
                and all(first[k] == second.get(k) for k in ("suite", "tests", "failed"))
            ):
                counts["tests"] += total
                counts["failed"] += len(failed)
                continue
        counts["unverified_groups"] += 1
    return counts


def review_digest(link: Connection) -> Row:
    """Project a bounded, checked parent chain without issuing a client profile."""
    from . import agent_memory, agent_plan
    from .connection import explain

    active = link.active()
    if not active:
        raise ValueError("No current receipt")
    folder = active.root
    runs: list[Row] = []
    seen: set[str] = set()
    while len(runs) < REVIEW_LIMIT:
        session, report, record = agent_memory.load_entry(link, folder)
        if report["state"] != "COMPLETED" or report["receipt"] in seen:
            raise ValueError("Incomplete or repeated receipt")
        if not runs and active.grant != session.grant:
            raise ValueError("Changed grant")
        if runs and runs[-1]["parent"] != report["receipt"]:
            raise ValueError("Mismatched parent")
        rules = agent_memory.identity(record)
        if runs and rules != runs[-1]["rules"]:
            raise ValueError("Changed criteria")
        seen.add(report["receipt"])
        row: Row = dict(
            receipt=report["receipt"],
            parent=record["parent"],
            rules=rules,
            gate=report["gate"],
            category=explain(report)["category"],
        )
        for stage in report.get("stages", []):
            if stage["kind"] == "project" and stage["gate"] != "NOT_RUN":
                data = agent_plan.project_result(session.folder, report["receipt"], record)
                row["project"] = project_counts(data)
        runs.append(row)
        if not record["parent"]:
            break
        folder = Path(session.ticket["previous"]).parent
    current = link.active()
    if not current or current.grant != active.grant:
        raise ValueError("Active approval changed")
    return dict(
        format="agent-review/1",
        execution="NOT_RUN",
        client_session="NOT_RUN",
        release="UNDECIDED",
        truncated=bool(runs[-1]["parent"]),
        runs=runs[::-1],
    )


def handoff(
    connection: Path | None = None,
    project: Path | None = None,
    role: str = "",
    out: Path | None = None,
    review: bool = False,
) -> None:
    """Show the next role, export a redacted receipt chain with --review, or create profiles."""
    from .connection import selected

    try:
        link = selected(connection, project)
        if review:
            if role or out:
                raise ValueError("Review does not issue profiles")
            typer.echo(json.dumps(review_digest(link)))
            return
        if bool(role) != bool(out):
            raise ValueError("Provide both role and output")
        before = binding(link, role) if role else ""
        result = brief(link)
        if out:
            validate(link, role, before)
            if role == "repair" and result.get("gate") != "BLOCK":
                raise ValueError("No failure to repair")
            if role == "runner" and result["state"] != "AVAILABLE":
                raise ValueError("Review a fresh check first")
            dest = out.absolute()
            if dest.resolve() != dest or dest.is_relative_to(link.project):
                raise ValueError("Choose a new folder outside the project")
            dest.mkdir(mode=0o700)
            agent_profiles.profiles(
                dest,
                ["agent-link-serve", str(link.root), link.pin, "--role", role, "--scope", before],
            )
            result.update(role=role, scope=before)
        typer.echo(json.dumps(result))
    except (*ERRORS, RuntimeError, ImportError) as exc:
        raise typer.BadParameter(
            "Check the role, active grant, evidence and output folder."
        ) from exc
