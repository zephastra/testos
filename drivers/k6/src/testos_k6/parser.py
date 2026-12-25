import json
import re
import statistics
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from testos_contracts import PerformanceScenario, RunObservations

from .operations import operations_for


@dataclass(frozen=True)
class K6RunResult:
    summary_path: Path
    points_path: Path
    stdout_path: Path
    stderr_path: Path
    returncode: int
    generator_cpu_max: float | None
    generator_cpu_sustained_max_seconds: float | None
    timed_out: bool
    cancelled: bool


def _metric_values(metrics: dict[str, Any], name: str) -> dict[str, Any]:
    metric = metrics.get(name, {})
    if isinstance(metric, dict):
        values = metric.get("values", metric)
        if isinstance(values, dict):
            return values
    return {}


def percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile / 100
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _timestamp(value: str) -> float:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


Point = tuple[str, float, float, str | None]


def iter_points(lines: Iterable[str], *, pair: bool = False) -> Iterator[Point]:
    """Use the same metric names, dimensions and timestamps for summaries and windows."""
    # Only short, single-operation runs opt in. k6 emits the response, operation
    # check and workflow outcome separately. Never join by proximity or file order.
    required = {
        "http_req_duration",
        "http_req_failed",
        "testos_operation_result",
        "testos_workflow_failed",
    }
    groups: dict[str, dict[str, Point]] = {}
    for line in lines:
        if not line.strip():
            continue
        payload = json.loads(line)
        if payload.get("type") != "Point":
            continue
        data = payload.get("data", {})
        tags = data.get("tags") or {}
        dimension = (
            tags.get("testos_vu")
            if payload["metric"] == "testos_workflow_failed"
            else tags.get("operation")
        )
        point: Point = (
            payload["metric"],
            _timestamp(data["time"]),
            float(data["value"]),
            dimension,
        )
        if not pair or point[0] not in required:
            yield point
            continue
        sample = tags.get("testos_sample")
        if not isinstance(sample, str) or not re.fullmatch(r"[1-5]-(0|[1-9][0-9]{0,5})", sample):
            raise ValueError("Missing or invalid k6 sample identifier")
        group = groups.setdefault(sample, {})
        if point[0] in group:
            raise ValueError("Duplicate k6 sample metric")
        group[point[0]] = point
    for sample, group in groups.items():
        if set(group) != required:
            raise ValueError("Incomplete k6 sample")
        _, stamp, _, operation = group["http_req_duration"]
        _, _, result, field = group["testos_operation_result"]
        _, _, failure, source = group["http_req_failed"]
        _, _, workflow, vu = group["testos_workflow_failed"]
        if (
            vu != sample.split("-")[0]
            or not operation
            or source != operation
            or field != operation
            or result not in (0, 1, 2)
            or failure != int(result == 1)
            or workflow != int(result != 0)
        ):
            raise ValueError("Inconsistent k6 sample")
        for name, _, value, tag in group.values():
            yield name, stamp, value, tag


def parse_points(
    points_path: Path,
    *,
    run_id: str,
    scenario: PerformanceScenario,
    generator_cpu_max: float | None = None,
    generator_cpu_sustained_max_seconds: float | None = None,
    dropped_iterations: int = 0,
) -> RunObservations:
    with points_path.open(encoding="utf-8") as stream:
        points = list(
            iter_points(stream, pair=scenario.driver_options.get("receipt_clock") == "response-v1")
        )

    if not points:
        raise ValueError("k6 output contains no metric points")

    start_time = min(timestamp for _, timestamp, _, _ in points)
    steady_seconds = scenario.steady_state_seconds
    window_start = start_time + scenario.measurement.start_after_seconds
    window_end = window_start + steady_seconds
    window = [
        (metric, value, operation)
        for metric, timestamp, value, operation in points
        if window_start <= timestamp < window_end
    ]

    durations = [value for metric, value, _ in window if metric == "http_req_duration"]
    failures = [value for metric, value, _ in window if metric == "http_req_failed"]
    request_count = len(durations)
    error_count = sum(1 for value in failures if value > 0)

    metrics: dict[str, float] = {}
    if durations:
        metrics.update(
            {
                "http_req_duration.avg": statistics.mean(durations),
                "http_req_duration.med": percentile(durations, 50),
                "http_req_duration.p95": percentile(durations, 95),
                "http_req_duration.p99": percentile(durations, 99),
            }
        )
    metrics["http_req_failed.rate"] = error_count / request_count if request_count else 0.0
    operations = operations_for(scenario)
    if operations:
        workflows = [value for name, value, _ in window if name == "testos_workflow_failed"]
        if workflows:
            metrics["workflow_failed.rate"] = sum(workflows) / len(workflows)
            metrics["workflow_completed.count"] = float(len(workflows))
            if scenario.driver_options.get("min_participating_vus"):
                participants = [tag for name, _, tag in window if name == "testos_workflow_failed"]
                # A partial set of tags cannot establish per-VU coverage.
                if all(
                    isinstance(tag, str)
                    and tag.isascii()
                    and tag.isdecimal()
                    and not tag.startswith("0")
                    for tag in participants
                ):
                    metrics["workflow_participating_vus.count"] = float(len(set(participants)))
        for operation in operations:
            samples = [
                value
                for metric, value, tag in window
                if tag == operation.id and metric == "testos_operation_result"
            ]
            elapsed = [
                value
                for metric, value, tag in window
                if tag == operation.id and metric == "http_req_duration"
            ]
            name = f"operation_{operation.id}"
            metrics[f"{name}.count"] = float(len(samples))
            if samples:
                metrics[f"{name}.rate"] = sum(value > 0 for value in samples) / len(samples)
                metrics[f"{name}.http_failed"] = float(samples.count(1))
                metrics[f"{name}.assertion_failed"] = float(samples.count(2))
                if scenario.driver_options.get("session_field"):
                    metrics[f"{name}.session_failed"] = float(samples.count(3))
            if elapsed:
                metrics[f"{name}.p95"] = percentile(elapsed, 95)

    return RunObservations(
        run_id=run_id,
        metrics=metrics,
        request_count=request_count,
        error_count=error_count,
        dropped_iterations=dropped_iterations,
        achieved_rps=request_count / steady_seconds if steady_seconds > 0 else None,
        expected_rps=scenario.expected_rps,
        generator_cpu_max=generator_cpu_max,
        generator_cpu_sustained_max_seconds=generator_cpu_sustained_max_seconds,
        steady_state_seconds=steady_seconds,
    )


def parse_summary(
    summary_path: Path,
    *,
    run_id: str,
    scenario: PerformanceScenario,
    generator_cpu_max: float | None = None,
    generator_cpu_sustained_max_seconds: float | None = None,
    points_path: Path | None = None,
) -> RunObservations:
    payload = json.loads(summary_path.read_text(encoding="utf-8"))
    metrics = payload.get("metrics", {})
    dropped = _metric_values(metrics, "dropped_iterations")

    if points_path is not None and points_path.exists():
        return parse_points(
            points_path,
            run_id=run_id,
            scenario=scenario,
            generator_cpu_max=generator_cpu_max,
            generator_cpu_sustained_max_seconds=generator_cpu_sustained_max_seconds,
            dropped_iterations=int(dropped.get("count", 0)),
        )

    duration = _metric_values(metrics, "http_req_duration")
    failed = _metric_values(metrics, "http_req_failed")
    requests = _metric_values(metrics, "http_reqs")
    iterations = _metric_values(metrics, "iterations")
    dropped = _metric_values(metrics, "dropped_iterations")

    flat_metrics: dict[str, float] = {}
    for key, value in duration.items():
        if isinstance(value, (int, float)):
            normalized = key.replace("p(", "p").replace(")", "")
            flat_metrics[f"http_req_duration.{normalized}"] = float(value)
    for key, value in failed.items():
        if isinstance(value, (int, float)):
            flat_metrics[f"http_req_failed.{key}"] = float(value)
    for key, value in requests.items():
        if isinstance(value, (int, float)):
            flat_metrics[f"http_reqs.{key}"] = float(value)
    for key, value in iterations.items():
        if isinstance(value, (int, float)):
            flat_metrics[f"iterations.{key}"] = float(value)

    request_count = int(requests.get("count", iterations.get("count", 0)))
    error_rate = float(failed.get("rate", 0.0))
    error_count = int(failed.get("fails", round(error_rate * request_count)))
    achieved_rps = requests.get("rate", iterations.get("rate"))

    return RunObservations(
        run_id=run_id,
        metrics=flat_metrics,
        request_count=request_count,
        error_count=error_count,
        dropped_iterations=int(dropped.get("count", 0)),
        achieved_rps=float(achieved_rps) if achieved_rps is not None else None,
        expected_rps=scenario.expected_rps,
        generator_cpu_max=generator_cpu_max,
        generator_cpu_sustained_max_seconds=generator_cpu_sustained_max_seconds,
        steady_state_seconds=scenario.steady_state_seconds,
    )
