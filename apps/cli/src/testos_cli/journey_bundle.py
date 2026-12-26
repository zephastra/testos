"""Portable redacted journey receipts, anchored by a digest kept outside the bundle."""

import json
import re
from pathlib import Path
from typing import Any

import typer

from . import agent_kit, agent_memory, connection, journey_history
from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]
FORMAT = "journey-evidence/1"


def require(condition: object) -> None:
    if not condition:
        raise ValueError("Unverified journey evidence")


def passed(row: Row, info: Row) -> None:
    workers, conflicts = info.get("parallel", {}).get(str(row["step"]), [1, 0])
    require(1 <= workers <= 4 and 0 <= conflicts < workers)
    calls = row["calls"]
    require(len(calls) == workers)
    require(sum(c["status"] == "PASS" for c in calls) == workers - conflicts)
    require(sum(c["status"] == "CONFLICT" and c["http_status"] == 409 for c in calls) == conflicts)
    if workers > 1:
        require(row["batch"]["completed"] == workers and row["batch"]["overlap_ns"] > 0)
    require(
        all(
            t["matched"] is True
            and not any(
                t[k]
                for k in (
                    "missing_effects",
                    "unexpected_effects",
                    "wrong_operation",
                    "mismatched_columns",
                )
            )
            for t in row["tables"]
        )
    )
    require(not any(row["files"].values()))
    if mode := info["monitors"].get(str(row["step"])):
        monitor = row["observer"]
        require(
            monitor["mode"] == mode
            and monitor["observations"]
            and monitor["gate"] == "PASS"
            and not monitor["failed_limits"]
        )
    if row["step"] == info["linked"]:
        facts = row["correlation"]
        require(facts["response_row_matched"] and facts["closed"] and 1 <= facts["samples"] <= 50)
        require(0 <= facts["first_seen_ms"] <= facts["limit_ms"] <= facts["deadline_ms"])
        require(facts["first_seen_ms"] <= facts["elapsed_ms"] <= facts["deadline_ms"])
        require(
            not any(facts[k] for k in ("missing", "unexpected", "duplicates", "failed", "late"))
        )
        if stable := info.get("stable_ms"):
            require(facts["stable_ms"] == stable and facts["stable_observed_ms"] >= stable > 0)
        if info["cache"]:
            require(facts["cache_matched"] is True)


def point(entry: Row, digest: str) -> Row:
    require(set(entry) == {"receipt", "flow"})
    report, flow = entry["receipt"], entry["flow"]
    require(fingerprint(report) == digest and fingerprint(flow) == report["sources"]["flow"]["sha"])
    info = report["facts"]["journey"]
    require(info["format"] == FORMAT and report["release"] == "UNDECIDED")
    steps = flow["steps"]
    require(len(steps) == info["steps"] and 2 <= len(steps) <= 8)
    recovery = flow["recovery"]
    require(recovery in ("REQUIRED", "RESTORED", "UNCHANGED"))
    gate = "PASS"
    for i, row in enumerate(steps, 1):
        require(row["step"] == i)
        if gate != "PASS":
            require(row["status"] == "NOT_RUN")
            continue
        if row["status"] == "NOT_RUN":
            gate = "INCONCLUSIVE"
            continue
        if row.get("reason") != "baseline_unavailable":
            require(row["action"] == fingerprint([flow["run"], i]))
        gate = row["status"]
        require(gate in ("PASS", "INCONCLUSIVE", "BLOCK"))
        if gate == "PASS":
            passed(row, info)
    if gate == "PASS" and recovery == "REQUIRED":
        gate = "INCONCLUSIVE"
    if (info["managed"] or info["linked"]) and gate == "PASS":
        require(flow["snapshots"]["before"] == flow["snapshots"]["restored"])
    require(gate == flow["gate"] == report["gate"])
    require(
        report["facts"]["stages"] == [dict(kind="flow", gate=gate, steps=steps, recovery=recovery)]
    )
    return dict(
        receipt=digest,
        rules=info["rules"],
        revision=info["revision"],
        gate=gate,
        steps=steps,
        recovery=recovery,
        parent=info["parent"],
    )


def verify(bundle: Row, digest: str) -> Row:
    require(re.fullmatch("[0-9a-f]{64}", digest) and bundle["format"] == FORMAT)
    current = point(bundle["current"], digest)
    result: Row = dict(
        status="VERIFIED",
        gate=current["gate"],
        recovery=current["recovery"],
        receipt=digest,
        execution="NOT_RUN",
        release="UNDECIDED",
    )
    if current["parent"]:
        previous = point(bundle["previous"], current["parent"])
        result["comparison"] = journey_history.compare(previous, current)
    else:
        require(bundle["previous"] is None)
    require(set(bundle) == {"format", "current", "previous"})
    return result


def entry(link: connection.Connection, folder: Path) -> Row:
    session, report, record = agent_memory.load_entry(link, folder)
    require(record["format"] == "agent-plan/10" and report["state"] == "COMPLETED")
    return dict(
        receipt=read(session.folder / "receipt.json"), flow=read(session.folder / "flow.json")
    )


def export_journey(
    destination: Path, connection_path: Path | None = typer.Option(None, "--connection")
) -> None:
    """Export the active redacted journey and its direct parent to a new JSON file."""
    try:
        link = connection.operator(connection_path)
        current = link.active()
        if not current:
            raise ValueError("No active result")
        digest = current.result()["receipt"]
        item = entry(link, current.root)
        previous = current.ticket["previous"]
        bundle = dict(
            format=FORMAT,
            current=item,
            previous=entry(link, Path(previous).parent) if previous else None,
        )
        result = verify(bundle, digest)
        require(destination.suffix.lower() == ".json" and len(json.dumps(bundle)) <= 1024 * 1024)
        write(destination.absolute(), bundle)
        require(verify(read(destination.absolute()), digest) == result)
        typer.echo(json.dumps(result))
    except (*agent_kit.ERRORS, IndexError, AttributeError) as exc:
        raise typer.BadParameter("Use a verified journey and a fresh JSON destination.") from exc


def verify_journey(bundle: Path, receipt: str = typer.Option(..., "--receipt")) -> None:
    """Verify the bundle offline with the receipt obtained separately from the trusted run."""
    try:
        typer.echo(json.dumps(verify(read(bundle.absolute()), receipt)))
    except (*agent_kit.ERRORS, IndexError, AttributeError) as exc:
        raise typer.BadParameter(
            "Evidence incomplete or different from the trusted receipt."
        ) from exc
