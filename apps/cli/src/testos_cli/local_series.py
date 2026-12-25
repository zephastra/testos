"""Explicitly budgeted local k6 segments. Never extrapolate capacity from this report."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer
from testos_contracts import PerformanceScenario

from .load_history import read_measurement
from .local_load import run
from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]


def evaluate(parts: list[Record], expected: int) -> Record:
    if not 2 <= expected <= 4 or not 1 <= len(parts) <= expected:
        raise ValueError("Invalid segment count")
    if len({p["plan"] for p in parts}) != 1 or len({p["id"] for p in parts}) != len(parts):
        raise ValueError("Repeated evidence or scope mismatch")
    totals = windows = requests = 0
    gaps = []
    window_gaps: list[float | None] = []
    request_gaps: list[float | None] = []
    previous_window: Record | None = None
    durations = set()
    prior = None
    data = []
    invalid = False
    for part in parts:
        start = datetime.fromisoformat(part["started"])
        stop = datetime.fromisoformat(part["finished"])
        if part["profile"] != "soak" or stop <= start or (prior and start <= prior):
            raise ValueError("Expected ordered non-overlapping soak measurements")
        measured = part.get("window") if part["validity"] == "VALID" else None
        if prior:
            if previous_window and measured:
                if measured["start"] < previous_window["end"]:
                    raise ValueError("Overlapping sample windows")
                window_gaps.append(round(measured["start"] - previous_window["end"], 4))
                request_gaps.append(round(measured["first"] - previous_window["last"], 4))
            else:
                window_gaps.append(None)
                request_gaps.append(None)
            gaps.append(round((start - prior).total_seconds(), 3))
        previous_window = measured
        prior = stop
        row = {k: part[k] for k in ("id", "validity", "gate", "performance", "response")}
        data.append(row)
        if part["validity"] != "VALID":
            invalid = True
            continue
        series = part["timeline"]
        duration = sum(w["seconds"] for w in series["windows"])
        if (
            not measured
            or start.tzinfo is None
            or stop.tzinfo is None
            or not start.timestamp()
            <= measured["start"]
            <= measured["first"]
            <= measured["last"]
            < measured["end"]
            <= stop.timestamp() + 1
            or measured["end"] - measured["start"] != duration
            or not duration
            or duration > 1800
            or series["missing_windows"]
            or not series["generator"]["samples"]
            or (stop - start).total_seconds() + 1 < duration
        ):
            raise ValueError("Incomplete timing evidence")
        durations.add(duration)
        totals += duration
        windows += len(series["windows"])
        requests += part["requests"]
        row.update(
            measured_seconds=duration,
            requests=part["requests"],
            failures=sum(w["failures"] for w in series["windows"]),
            max_cpu_sample_gap=series["generator"]["max_sample_gap_seconds"],
            saturation_seconds=series["generator"]["longest_saturation_seconds"],
            p95_ms=part["p95_ms"],
            max_request_gap=series["max_gap_seconds"],
        )
    if len(durations) > 1:
        raise ValueError("Different segment durations")
    complete = len(parts) == expected and not invalid
    gate = "INCONCLUSIVE"
    if any(p["gate"] == "BLOCK" for p in parts):
        gate = "BLOCK"
    elif complete and all(p["gate"] == "PASS" for p in parts):
        gate = "PASS"
    return dict(
        plan=parts[0]["plan"],
        segments=data,
        requested=expected,
        complete=complete,
        measured_seconds=totals,
        windows=windows,
        requests=requests,
        between_runs_seconds=gaps,
        between_windows_seconds=window_gaps,
        between_requests_seconds=request_gaps,
        gate=gate,
        release="UNDECIDED",
        scope="Segment gaps are unmeasured.",
    )


def review(root: Path, refs: list[str], expected: int) -> Record:
    if not 1 <= len(refs) <= expected <= 4:
        raise ValueError("Invalid segment references")
    rows = []
    for pair in refs:
        rid, sha = pair.split(":")
        rows.append(read_measurement(root, rid, sha))
    return dict(evaluate(rows, expected), parts=refs)


def collect(root: Path, plan: PerformanceScenario, count: int, approved: str) -> Record:
    if type(count) is not int or not 2 <= count <= 4:
        raise ValueError("Use 2 to 4 segments")
    single = run(root, plan, "soak", "")
    binding = dict(
        format="local-series/1", segment=single["digest"], segments=count, stop_on_error=True
    )
    digest = fingerprint(binding)
    if not approved:
        return dict(
            status="PREVIEW",
            digest=digest,
            **binding,
            target=single["url"],
            engine=single["engine"],
            operation=single["operation"],
            stages=single["stages"],
            latency=single["latency"],
            expected=single["expected"],
            measured_seconds=single["duration_seconds"] * count,
            points_budget_mib=count * 96,
            next="Review all segments. Repeat with --approve <digest>. Each restarts k6.",
        )
    if approved != digest:
        raise ValueError("Changed segment count or scope")
    series = uuid4().hex
    directory = home(root) / "series" / series
    directory.mkdir(parents=True)

    def write(name: str, data: Record) -> None:
        with (directory / name).open("x", encoding="utf8") as handle:
            json.dump(data, handle, allow_nan=False)

    write("plan.json", binding)
    refs = []
    for i in range(count):
        # The existing runner re-resolves the engine and validates the exact scope each time.
        row = run(root, plan, "soak", binding["segment"])
        rid, sha = row["id"], row["sha"]
        write(f"segment-{i + 1}.json", dict(id=rid, sha=sha))
        refs.append(f"{rid}:{sha}")
        verified = read_measurement(root, rid, sha)
        if (
            verified["plan"] != binding["segment"]
            or verified["validity"] != "VALID"
            or verified["response"] != "PASS"
            or verified["gate"] == "BLOCK"
            or (verified["gate"] != "PASS" and verified["performance"] != "NOT_ASSESSED")
        ):
            break
    result = dict(review(root, refs, count), series=series, approval=digest)
    write("report.json", result)
    return result


def series_result(
    part: list[str] = typer.Option(..., "--part", help="Repeat in order, each as RUN_ID:SHA."),
    expected: int = typer.Option(..., min=2, max=4),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
) -> None:
    """Verify local soak segments without running requests. Report all inter-run gaps."""
    try:
        result = review(project, part, expected)
        typer.echo(json.dumps(result, indent=2, allow_nan=False))
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        ImportError,
        RuntimeError,
        OverflowError,
        RecursionError,
    ) as exc:
        typer.echo("INCONCLUSIVE: invalid segment evidence, plan or order", err=True)
        raise typer.Exit(2) from exc
    raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))
