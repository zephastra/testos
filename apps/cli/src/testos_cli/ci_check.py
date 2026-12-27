"""Local CI uses the same one-shot grants. Never provision credentials or approve here."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as xml
from pathlib import Path

import typer

from . import agent_kit, connection


def matches_revision(root: Path, revision: str) -> bool:
    """Check Git HEAD and the scanned project sources without running Git filters."""
    from .project_impact import changes
    from .project_scan import scan

    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", revision):
        return False
    try:
        files: dict[str, bytes] = {}
        data = scan(root, inventory=files)
        commit, changed, missing = changes(root, files, "HEAD")
        return commit == revision and not (
            changed or missing or data["truncated"] or data["skipped"]
        )
    except agent_kit.ERRORS:
        return False


def junit_summary(gate: str, receipt: str = "") -> str:
    """One XML test per approved run, with no project paths, inputs or response data."""
    if not isinstance(receipt, str) or not re.fullmatch("[0-9a-f]{64}", receipt):
        receipt = ""
        if gate == "PASS":
            gate = "INCONCLUSIVE"
    failed = gate == "BLOCK"
    incomplete = not failed and gate != "PASS"
    suite = xml.Element(
        "testsuite",
        name="TestOS",
        tests="1",
        failures=str(int(failed)),
        errors=str(int(incomplete)),
    )
    case = xml.SubElement(suite, "testcase", classname="testos.approved", name="approved plan")
    if failed:
        xml.SubElement(case, "failure", message="BLOCK")
    if incomplete:
        xml.SubElement(case, "error", message="INCONCLUSIVE")
    if receipt:
        xml.SubElement(case, "system-out").text = "receipt=" + receipt
    return xml.tostring(suite, encoding="unicode")


def ci_check(
    project: Path | None = None,
    connection_path: Path | None = typer.Option(None, "--connection"),
    plan_pin: str | None = None,
    junit: bool = typer.Option(False, "--junit", help="Emit one JUnit result for a pinned check."),
    base: str = "",
    revision: str | None = None,
    history: bool = False,
) -> None:
    """Print change impact only, or consume an explicitly pinned local approval once."""
    try:
        if history and not base:
            raise ValueError("History requires explicit Git base")
        if revision is not None and (not plan_pin or base or not revision):
            raise ValueError("A revision requires a pinned plan")
        if base:
            if (
                not project
                or connection_path
                or plan_pin
                or junit
                or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", base)
            ):
                raise ValueError("Supply only project and a full base commit")
            from .project_center import analyze

            impact = analyze(project.resolve(strict=True), base=base)
            if history:
                from .agent_memory import recommend
                from .assist import propose

                bound = connection.selected(None, project)
                impact["regression_review"] = recommend(bound, impact)
                review = propose(bound, describe=True)
                impact["pack_review"] = review["focus"]["regression_review"]
                impact["coverage"] = review["focus"]["coverage"]
                impact["next"] = review["next"]
                impact["choices"] = review["choices"]
                if impact["regression_review"]["unverified"]:
                    impact["history_incomplete"] = True
                    impact["next"] = "review_incomplete_history"
            typer.echo(
                json.dumps(
                    dict(mode="impact", execution="NOT_RUN", release="UNDECIDED", impact=impact)
                )
            )
            return
        if not project and not connection_path:
            raise ValueError("Choose a project")
        link = connection.selected(connection_path, project)
        if junit and not plan_pin:
            raise ValueError("A dry run cannot produce a test result")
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
        if revision and not matches_revision(link.bound_project(), revision):
            if junit:
                typer.echo(junit_summary("INCONCLUSIVE"))
            else:
                typer.echo(
                    json.dumps(
                        dict(
                            gate="INCONCLUSIVE",
                            execution="NOT_RUN",
                            release="UNDECIDED",
                            reason="revision_or_scanned_sources_mismatch",
                        )
                    )
                )
            raise typer.Exit(2)
        report = current.run(require_fresh=True)
        if report["state"] != "COMPLETED" or not re.fullmatch(
            "[0-9a-f]{64}", report.get("receipt", "")
        ):
            raise ValueError("Missing receipt")
        gate = report["gate"]
        output: dict[str, object] = dict(
            mode="approved", plan=plan_pin, result=link.feedback(current, report)
        )
        if revision:
            stable = matches_revision(link.project, revision)
            if not stable:
                if gate != "BLOCK":
                    gate = "INCONCLUSIVE"
                # Keep the receipt available without advertising a passing CI result
                # to integrations that only read result.gate.
                output["result"] = dict(
                    gate=gate,
                    release="UNDECIDED",
                    receipt=report["receipt"],
                    original_gate=report["gate"],
                    reason="revision_or_scanned_sources_changed",
                )
            output.update(revision=revision, revision_matched=stable, gate=gate)
        typer.echo(junit_summary(gate, report["receipt"]) if junit else json.dumps(output))
    except typer.Exit:
        raise
    except (*agent_kit.ERRORS, ImportError):
        if junit:
            typer.echo(junit_summary("INCONCLUSIVE"))
            raise typer.Exit(2) from None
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
    if gate != "PASS":
        raise typer.Exit(1 if gate == "BLOCK" else 2)
