"""Local CI uses the same one-shot grants. Never provision credentials or approve here."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from . import agent_kit, connection


def ci_check(
    project: Path | None = None,
    connection_path: Path | None = typer.Option(None, "--connection"),
    plan_pin: str | None = None,
) -> None:
    """Print change impact only, or consume an explicitly pinned local approval once."""
    try:
        if not project and not connection_path:
            raise ValueError("Choose a project")
        link = connection.selected(connection_path, project)
        if plan_pin is None:
            impact = link.analyze_changes()
            typer.echo(
                json.dumps(
                    dict(mode="impact", execution="NOT_RUN", release="UNDECIDED", impact=impact)
                )
            )
            return
        current = link.active()
        if current is None or current.ticket["plan_pin"] != plan_pin:
            raise ValueError("Missing approval")
        # The runner must not reuse the result from an earlier job.
        if current.inspect()["state"] != "AVAILABLE":
            raise ValueError("Not available")
        report = current.run(require_fresh=True)
        if report["state"] != "COMPLETED":
            raise ValueError("Missing receipt")
        typer.echo(json.dumps(dict(mode="approved", plan=plan_pin, result=report)))
    except (*agent_kit.ERRORS, ImportError):
        typer.echo(
            json.dumps(
                dict(
                    gate="INCONCLUSIVE",
                    release="UNDECIDED",
                    reason="review_current_plan_and_approval",
                )
            )
        )
        raise typer.Exit(2) from None
    if report["gate"] != "PASS":
        raise typer.Exit(1 if report["gate"] == "BLOCK" else 2)
