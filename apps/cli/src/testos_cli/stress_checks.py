"""Bounded repeated measurements with fixed, independently supplied limits."""

from __future__ import annotations

from pydantic import Field, model_validator

from . import physics_trace, resource_trace
from .trace_check import Latency, Row, Strict


class SoakBudget(resource_trace.Budget):
    high_rss_bytes: int = Field(gt=0)
    max_high_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def window(self) -> SoakBudget:
        if self.high_rss_bytes >= self.peak_rss_bytes or self.max_high_ms >= self.min_duration_ms:
            raise ValueError("Choose a lower sustained threshold and a bounded window")
        return self


def soak(reference: Row, candidate: Row, limit: int) -> Row:
    budget = SoakBudget.model_validate(reference)
    facts = resource_trace.observe(
        budget.model_dump(exclude={"high_rss_bytes", "max_high_ms"}), candidate, limit
    )
    if not facts["complete"]:
        return facts
    series = resource_trace.Series.model_validate(candidate)
    last = 0
    start = None
    longest = total = 0
    for row in series.samples:
        if row.elapsed_ms < budget.warmup_ms:
            continue
        if row.rss_bytes <= budget.high_rss_bytes:
            start = None
        elif start is None:
            start = row.elapsed_ms
        else:
            total += row.elapsed_ms - last
            longest = max(longest, row.elapsed_ms - start)
        last = row.elapsed_ms
    return dict(**facts, longest_high_ms=longest, high_ms=total, allowed_high_ms=budget.max_high_ms)


class Performance(Strict):
    baseline: Latency
    windows: int = Field(ge=3, le=1440)
    max_slow_windows: int | None = Field(default=None, ge=0, le=1440)
    max_consecutive: int = Field(ge=0, le=10)

    @model_validator(mode="after")
    def check(self) -> Performance:
        if self.max_slow_windows is not None and self.max_slow_windows >= self.windows:
            raise ValueError("Choose a bounded cumulative budget")
        if not self.baseline.valid or self.baseline.failed or self.max_consecutive >= self.windows:
            raise ValueError("Invalid reference")
        return self


class Windows(Strict):
    closed: bool
    samples: list[Latency] = Field(max_length=1440)


def sustained(reference: Row, candidate: Row, limit: int) -> Row:
    budget = Performance.model_validate(reference)
    samples = Windows.model_validate(candidate)
    baseline = budget.baseline
    if (
        not samples.closed
        or len(samples.samples) != budget.windows
        or any(
            not s.valid
            or s.profile != baseline.profile
            or s.requests != baseline.requests
            or s.failed > s.requests
            for s in samples.samples
        )
    ):
        return dict(complete=False)
    streak = peak = slow = 0
    incidents = 0
    first_slow = last_slow = None
    for index, row in enumerate(samples.samples, 1):
        if 100 * row.p95_us > (100 + limit) * baseline.p95_us:
            incidents += int(streak == 0)
            first_slow = first_slow or index
            last_slow = index
            slow += 1
            streak += 1
            peak = max(peak, streak)
        else:
            streak = 0
    return dict(
        complete=True,
        windows=budget.windows,
        slow_windows=slow,
        slow_episodes=incidents,
        first_slow=first_slow,
        last_slow=last_slow,
        **(
            dict(total_permitted=budget.max_slow_windows)
            if budget.max_slow_windows is not None
            else {}
        ),
        slow_streak=peak,
        permitted=budget.max_consecutive,
        failed=sum(w.failed for w in samples.samples),
        peak_p95_us=max(w.p95_us for w in samples.samples),
        baseline_us=baseline.p95_us,
    )


class Sweep(Strict):
    cases: list[physics_trace.Course | physics_trace.Arena] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def distinct(self) -> Sweep:
        if (
            len({c.model_dump_json() for c in self.cases}) != len(self.cases)
            or len({c.ticks for c in self.cases}) != 1
        ):
            raise ValueError("Use distinct worlds with a shared time horizon")
        return self


def sweep(reference: Row, candidate: Row, limit: int) -> Row:
    from .trace_check import Limits, verdict

    cases = Sweep.model_validate(reference).cases
    scope = Limits(
        format="trace-check/1",
        kind="mujoco",
        limit=limit,
        reference="world.json",
        candidate="trace.json",
    )
    trials = [physics_trace.replay(case, candidate, limit) for case in cases]
    routes = [i for i, case in enumerate(cases, 1) if isinstance(case, physics_trace.Course)]
    if not all(t["complete"] for t in trials):
        return dict(complete=False)
    route = scope.model_copy(update={"kind": "route"})
    failed = [
        i for i, t in enumerate(trials, 1) if verdict(route if i in routes else scope, t) != "PASS"
    ]
    return dict(
        complete=True,
        cases=len(cases),
        failed_cases=failed,
        route_cases=routes,
        contacts=sum(t["contacts"] for t in trials),
        worst_error_um=max(t["final_error_um"] for t in trials),
        trials=trials,
    )
