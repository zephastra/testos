"""Operator-issued, project-scoped stdio profiles. A role only removes capabilities."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from . import agent_profiles
from .project_scan import fingerprint
from .state_check import ERRORS

if TYPE_CHECKING:
    from .connection import Connection

Row = dict[str, Any]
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


def handoff(
    connection: Path | None = None,
    project: Path | None = None,
    role: str = "",
    out: Path | None = None,
) -> None:
    """Show the next role, or create scoped agent profiles in a new private folder."""
    from .connection import selected

    try:
        link = selected(connection, project)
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
