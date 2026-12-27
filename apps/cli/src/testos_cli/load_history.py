"""Read only the requested local measurement. A two-run delta is never a release gate."""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import typer
from testos_contracts import PerformanceScenario, RunObservations

from .local_load import assess
from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]


def read_measurement(root: Path, key: str, sha: str) -> Record:
    if not re.fullmatch("[a-f0-9]{32}", key) or not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Invalid run or digest")
    folder = home(root) / "performance" / key

    def read(name: str) -> Record:
        path = folder / name
        if path.resolve(strict=True) != path or path.stat().st_size > 131072:
            raise ValueError("Invalid evidence")
        obj = json.loads(path.read_text(encoding="utf8"))
        if not isinstance(obj, dict):
            raise ValueError("Invalid evidence")
        return obj

    report = read("report.json")
    plan = read("plan.json")
    if (
        fingerprint(report) != sha
        or report["id"] != key
        or report["plan"] != fingerprint(plan)
        or plan["project"] != fingerprint(str(root.resolve()))
        or plan["format"] not in ("local-load/1", "local-load/2")
        or (plan["format"] == "local-load/2" and plan["profile"] != "soak")
        or report["profile"] != plan["profile"]
        or report["release"] != "UNDECIDED"
    ):
        raise ValueError("Inconsistent evidence")
    fields = ("id", "plan", "finished", "profile", "gate", "validity", "response", "performance")
    row = {k: report[k] for k in fields}
    row["started"] = report.get("started")
    if plan["format"] == "local-load/2" and ("observations" in report or "timeline" in report):
        from .local_soak import generator, timeline

        scenario = PerformanceScenario.model_validate(plan["spec"])
        obs = RunObservations.model_validate(report["observations"])
        bounds: Record = {}
        series = timeline(folder / "points.json", scenario, obs, bounds=bounds)
        row["window"] = bounds
        series["generator"] = generator(folder / "generator.json", scenario, obs)
        if series != report["timeline"] or obs.run_id != key:
            raise ValueError("Invalid soak evidence")
        if report["validity"] == "VALID" and series["missing_windows"]:
            raise ValueError("Incomplete soak")
        row["timeline"] = series
    if report["validity"] != "VALID":
        if report["gate"] != "INCONCLUSIVE":
            raise ValueError("Invalid gate")
        return row
    obs = RunObservations.model_validate(report["observations"])
    scenario = PerformanceScenario.model_validate(plan["spec"])
    expected = assess(scenario, obs)
    if obs.run_id != key or any(report[k] != v for k, v in expected.items()):
        raise ValueError("Cannot reproduce result")
    return dict(
        row,
        requests=obs.request_count,
        p95_ms=obs.metrics["operation_probe.p95"],
        failure_rate=obs.metrics["workflow_failed.rate"],
        rps=obs.achieved_rps,
    )


def delta(before: Record, after: Record) -> Record:
    if (
        before["id"] == after["id"]
        or before["plan"] != after["plan"]
        or before["validity"] != "VALID"
        or after["validity"] != "VALID"
        or datetime.fromisoformat(before["finished"]) >= datetime.fromisoformat(after["started"])
    ):
        raise ValueError("Incomparable scope, invalid, overlapping or unordered runs")
    return dict(
        baseline=before["id"],
        candidate=after["id"],
        status="OBSERVED",
        p95_change_ms=after["p95_ms"] - before["p95_ms"],
        failure_change_pp=(after["failure_rate"] - before["failure_rate"]) * 100,
        release="UNDECIDED",
    )


def performance_result(
    run_id: str,
    sha: str = typer.Option(...),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    baseline: str = typer.Option(""),
    baseline_sha: str = typer.Option(""),
) -> None:
    """Verify a locally pinned measurement and optionally compare a prior measurement."""
    try:
        if bool(baseline) != bool(baseline_sha):
            raise ValueError("Supply a baseline ID and digest together")
        row = read_measurement(project, run_id, sha)
        if "timeline" in row and row["validity"] == "VALID":
            from .local_soak import trend

            row["stability"] = trend(row["timeline"])
        if baseline:
            row["change"] = delta(read_measurement(project, baseline, baseline_sha), row)
        typer.echo(json.dumps(row, allow_nan=False))
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        ImportError,
        AttributeError,
        OverflowError,
        RecursionError,
    ) as exc:
        typer.echo("INCONCLUSIVE: invalid or incomparable evidence", err=True)
        raise typer.Exit(2) from exc
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(row["gate"], 2))
