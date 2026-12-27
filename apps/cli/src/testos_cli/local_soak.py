"""Minute windows for bounded single-GET soak runs. Windows are observations only."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from testos_contracts import PerformanceScenario, RunObservations
from testos_k6.parser import iter_points, percentile

Record = dict[str, Any]
LIMIT = 96 * 1024**2


def timeline(
    path: Path, plan: PerformanceScenario, obs: RunObservations, *, bounds: Record | None = None
) -> Record:
    """Optionally expose point times for multi-run review without changing saved timelines."""
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("Invalid soak points")
    digest = hashlib.sha256()

    def lines() -> Iterator[str]:
        size = 0
        with path.open("rb") as source:
            for line in source:
                size += len(line)
                if size > LIMIT or len(line) > 65536:
                    raise ValueError("Unexpected soak output")
                digest.update(line)
                yield line.decode("utf8")

    first = math.inf
    durations = []
    outcomes = []
    for metric, ts, value, dimension in iter_points(lines()):
        first = min(first, ts)
        if dimension != "probe":
            continue
        if metric == "http_req_duration":
            if value < 0 or not math.isfinite(value):
                raise ValueError("Invalid duration")
            durations.append((ts, value))
        if metric == "testos_operation_result":
            if value not in (0, 1, 2):
                raise ValueError("Invalid operation result")
            outcomes.append((ts, value))

    length = int(plan.steady_state_seconds)
    if length != plan.steady_state_seconds or not 4 <= length <= 1800:
        raise ValueError("Invalid soak window")
    start = first + plan.measurement.start_after_seconds
    end = start + length
    times = sorted((t, ms) for t, ms in durations if start <= t < end)
    checks = [(t, value) for t, value in outcomes if start <= t < end]
    if (
        not times
        or len(times) != len(checks)
        or len(times) != obs.request_count
        or percentile([ms for _, ms in times], 95) != obs.metrics["operation_probe.p95"]
        or sum(v > 0 for _, v in checks) / len(checks) != obs.metrics["operation_probe.rate"]
    ):
        raise ValueError("Inconsistent soak evidence")
    if bounds is not None:
        bounds.update(start=start, end=end, first=times[0][0], last=times[-1][0])
    windows = []
    # A final fraction shorter than four seconds joins the preceding minute.
    boundaries = [*range(0, length - 3, 60), length]
    for offset, stop in zip(boundaries[:-1], boundaries[1:], strict=True):
        latencies = [v for t, v in times if start + offset <= t < start + stop]
        results = [v for t, v in checks if start + offset <= t < start + stop]
        windows.append(
            dict(
                start_seconds=offset,
                seconds=stop - offset,
                requests=len(latencies),
                checks=len(results),
                failures=sum(v > 0 for v in results) if results else None,
                p95_ms=percentile(latencies, 95) if latencies else None,
            )
        )
    stamps = [start, *(t for t, _ in times), end]
    return dict(
        points_sha256=digest.hexdigest(),
        max_gap_seconds=round(max(b - a for a, b in zip(stamps[:-1], stamps[1:], strict=True)), 4),
        missing_windows=sum(not w["requests"] or not w["checks"] for w in windows),
        windows=windows,
    )


def trend(series: Record) -> Record:
    """Describe verified, equally sized full minutes, without inventing a target."""
    from statistics import median

    windows = series["windows"]
    if series["missing_windows"] or not windows:
        return dict(status="INCOMPLETE")
    full = [w for w in windows if w["seconds"] == 60]
    if len(full) < 6 or full != windows[: len(full)]:
        return dict(status="INSUFFICIENT_FULL_MINUTES")
    size = len(full) // 3
    if any(
        type(w.get("requests")) is not int
        or w["requests"] < 1
        or type(w.get("failures")) is not int
        or w["failures"] < 0
        or type(w.get("p95_ms")) not in (float, int)
        or not math.isfinite(w["p95_ms"])
        or w["p95_ms"] < 0
        for w in full
    ):
        return dict(status="INCOMPLETE")
    values = [w["p95_ms"] for w in full]
    first, last = median(values[:size]), median(values[-size:])
    # Report contiguous incidents without inventing an acceptance threshold.
    episodes: list[Record] = []
    start = None
    total = 0
    for minute, w in enumerate(full, 1):
        if w["failures"]:
            start = start or minute
            total += w["failures"]
        elif start is not None:
            episodes.append(dict(first=start, last=minute - 1, failures=total, next_clean=minute))
            start, total = None, 0
    if start is not None:
        episodes.append(dict(first=start, last=len(full), failures=total, next_clean=None))
    longest = streak = 0
    for window in full:
        streak = streak + 1 if window["failures"] else 0
        longest = max(longest, streak)
    return dict(
        status="OBSERVATION_ONLY",
        minutes=len(full),
        compared_minutes_each=size,
        median_minute_p95_first_ms=first,
        median_minute_p95_last_ms=last,
        median_minute_p95_change_ms=last - first,
        peak_minute_p95_ms=max(values),
        peak_minute=values.index(max(values)) + 1,
        first_to_last_p95_percent=round((last - first) * 100 / first, 3) if first else None,
        failure_episodes=len(episodes),
        recent_episodes=episodes[-10:],
        clean_minutes_at_end=len(full) - episodes[-1]["last"] if episodes else len(full),
        longest_failure_streak_minutes=longest,
        min_requests_per_minute=min(w["requests"] for w in full),
    )


def generator(path: Path, plan: PerformanceScenario, obs: RunObservations) -> Record:
    """Recheck host saturation against the unchanged kernel policy, including the peak time."""
    if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > 4 * 1024**2:
        raise ValueError("Invalid generator trace")
    payload = path.read_bytes()
    samples = json.loads(payload)
    if not isinstance(samples, list) or not 1 <= len(samples) <= 40000:
        raise ValueError("Invalid generator samples")
    previous = -1.0
    peak = streak = longest = ended = gap = 0.0
    for t, dt, cpu in samples:
        if not (
            previous < t < plan.steady_state_seconds
            and 0 <= cpu <= 1
            and 0 <= t
            and 0 <= dt <= plan.steady_state_seconds
            and (previous < 0 or math.isclose(dt, t - previous, abs_tol=1e-6))
        ):
            raise ValueError("Invalid CPU observation")
        previous = t
        peak = max(peak, cpu)
        gap = max(gap, dt)
        streak = streak + dt if cpu > plan.validity.generator_cpu_max else 0.0
        if streak > longest:
            longest, ended = streak, t
    if obs.generator_cpu_max != peak or obs.generator_cpu_sustained_max_seconds != longest:
        raise ValueError("Generator measurements disagree")
    return dict(
        samples=len(samples),
        sha256=hashlib.sha256(payload).hexdigest(),
        peak=peak,
        longest_saturation_seconds=longest,
        saturation_end_seconds=ended if longest else None,
        max_sample_gap_seconds=max(gap, plan.steady_state_seconds - previous),
    )
