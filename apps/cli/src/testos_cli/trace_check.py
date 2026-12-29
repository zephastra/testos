"""Evaluate bounded local telemetry. No process control, queue access or load generation."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Literal

import typer
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Limits(Strict):
    format: Literal["trace-check/1"]
    kind: Literal[
        "endurance",
        "sustained",
        "sweep",
        "route",
        "delivery",
        "outage",
        "transfer",
        "recovery",
        "reconcile",
        "queue",
        "process",
        "latency",
        "sequence",
        "resources",
        "mujoco",
        "motion",
        "idempotency",
        "api_shape",
    ]
    reference: str
    candidate: str
    limit: int = Field(ge=0, le=10**9)

    @model_validator(mode="after")
    def names(self) -> "Limits":
        if self.kind in ("sweep", "mujoco", "route") and self.limit > 100:
            raise ValueError("Use 0 to 100 mm")
        if (
            self.kind
            in (
                "api_shape",
                "idempotency",
                "reconcile",
                "transfer",
                "recovery",
                "delivery",
                "outage",
            )
            and self.limit
        ):
            raise ValueError("A zero limit is required")
        if self.reference.casefold() == self.candidate.casefold() or any(
            not re.fullmatch("[A-Za-z0-9_-]{1,72}[.]json", s)
            for s in (self.reference, self.candidate)
        ):
            raise ValueError("Use different local JSON filenames")
        return self


class QueueReference(Strict):
    submitted: list[str] = Field(min_length=1, max_length=2000)


class Delivery(Strict):
    id: str = Field(min_length=1, max_length=128)
    elapsed_ms: int = Field(ge=0)
    success: bool


class QueueTrace(Strict):
    closed: bool
    deliveries: list[Delivery] = Field(max_length=4000)


class SequenceReference(Strict):
    streams: list[list[str]] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_streams(self) -> "SequenceReference":
        if any(not stream for stream in self.streams) or not any(
            len(stream) > 1 for stream in self.streams
        ):
            raise ValueError("Declare nonempty streams and at least one ordered pair")
        if sum(map(len, self.streams)) > 2000:
            raise ValueError("Too many events")
        return self


class SequenceTrace(QueueTrace):
    ordered: bool


def reordered(streams: list[list[str]], deliveries: list[Delivery]) -> int:
    # The recorder provides the order. Durations are not timestamps.
    position: dict[str, int] = {}
    for index, event in enumerate(deliveries):
        position.setdefault(event.id, index)
    count = 0
    for stream in streams:
        observed = [position[key] for key in stream if key in position]
        if observed != sorted(observed):
            count += 1
    return count


class Sample(Strict):
    elapsed_ms: int = Field(ge=0)
    rss_bytes: int = Field(gt=0)


class ProcessTrace(Strict):
    samples: list[Sample] = Field(min_length=2, max_length=4096)
    exit_code: int
    survivors: int = Field(ge=0)
    complete: bool


class ProcessReference(Strict):
    exit_code: int
    max_gap_ms: int = Field(gt=0)
    min_duration_ms: int = Field(gt=0)


class Latency(Strict):
    profile: str = Field(pattern="^[0-9a-f]{64}$")
    requests: int = Field(gt=0)
    failed: int = Field(ge=0)
    p95_us: int = Field(gt=0, le=10**12)
    valid: bool


def validate_reference(plan: Limits, ref: Row) -> None:
    from . import (
        business_check,
        delivery_check,
        offline_methods,
        outage_check,
        physics_trace,
        recovery_check,
        resource_trace,
        stress_checks,
        transfer_check,
    )

    if plan.kind == "api_shape":
        offline_methods.shapes(ref)
        return
    models: dict[str, type[BaseModel]] = {
        "route": physics_trace.Course,
        "sweep": stress_checks.Sweep,
        "endurance": stress_checks.SoakBudget,
        "sustained": stress_checks.Performance,
        "queue": QueueReference,
        "sequence": SequenceReference,
        "latency": Latency,
        "process": ProcessReference,
        "resources": resource_trace.Budget,
        "motion": offline_methods.World,
        "idempotency": offline_methods.Attempts,
        "reconcile": business_check.Ledger,
        "delivery": delivery_check.Contract,
        "outage": outage_check.Scenario,
        "transfer": transfer_check.Contract,
        "recovery": recovery_check.Scenario,
        "mujoco": physics_trace.Arena,
    }
    models[plan.kind].model_validate(ref)


def validate_sample(plan: Limits, sample: Row) -> None:
    """Validate structure only. Never execute a method during pack development."""
    from . import (
        business_check,
        delivery_check,
        offline_methods,
        outage_check,
        physics_trace,
        recovery_check,
        resource_trace,
        stress_checks,
        transfer_check,
    )

    if plan.kind == "api_shape":
        offline_methods.shapes(sample)
        return
    models: dict[str, type[BaseModel]] = {
        "route": physics_trace.Program,
        "sweep": physics_trace.Program,
        "mujoco": physics_trace.Program,
        "endurance": resource_trace.Series,
        "resources": resource_trace.Series,
        "sustained": stress_checks.Windows,
        "queue": QueueTrace,
        "sequence": SequenceTrace,
        "latency": Latency,
        "process": ProcessTrace,
        "motion": offline_methods.Motion,
        "idempotency": offline_methods.Recorded,
        "reconcile": business_check.Observation,
        "delivery": delivery_check.Observation,
        "outage": outage_check.Strategy,
        "transfer": transfer_check.Observed,
        "recovery": recovery_check.Strategy,
    }
    models[plan.kind].model_validate(sample)


def method_pin(plan: Limits) -> str:
    import hashlib

    from . import (
        business_check,
        delivery_check,
        offline_methods,
        outage_check,
        physics_trace,
        recovery_check,
        resource_trace,
        stress_checks,
        transfer_check,
    )

    module = {
        "route": physics_trace,
        "sweep": stress_checks,
        "endurance": stress_checks,
        "sustained": stress_checks,
        "reconcile": business_check,
        "delivery": delivery_check,
        "outage": outage_check,
        "transfer": transfer_check,
        "recovery": recovery_check,
        "motion": offline_methods,
        "idempotency": offline_methods,
        "api_shape": offline_methods,
        "resources": resource_trace,
        "mujoco": physics_trace,
    }.get(plan.kind)
    paths = [__file__]
    if plan.kind in ("transfer", "recovery"):
        paths.append(business_check.__file__)
    if plan.kind == "recovery":
        from . import state_check

        paths.extend([transfer_check.__file__, state_check.__file__])
    if plan.kind == "sweep":
        paths.append(physics_trace.__file__)
    if plan.kind == "endurance":
        paths.append(resource_trace.__file__)
    if module and module.__file__:
        paths.append(module.__file__)
    return fingerprint(
        [
            plan.kind,
            [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths],
            physics_trace.pin() if plan.kind in ("mujoco", "sweep", "route") else None,
        ]
    )


def observe(plan: Limits, reference: Row, candidate: Row) -> Row:
    if plan.kind in (
        "sweep",
        "route",
        "sustained",
        "endurance",
        "recovery",
        "delivery",
        "outage",
        "transfer",
        "reconcile",
        "resources",
        "mujoco",
        "motion",
        "idempotency",
        "api_shape",
    ):
        from .capability_catalog import registry

        try:
            facts: Row = registry().resolve(plan.kind + "_trace", "method")(
                reference, candidate, plan.limit
            )
            return facts
        except (
            RuntimeError,
            ImportError,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            AttributeError,
        ):
            return {"complete": False}
    if plan.kind in ("queue", "sequence"):
        order: Row = {}
        if plan.kind == "sequence":
            streams = SequenceReference.model_validate(reference).streams
            source = [key for stream in streams for key in stream]
            ordered = SequenceTrace.model_validate(candidate)
            if not ordered.ordered:
                return {"complete": False}
            order = dict(
                streams=len(streams), reordered_streams=reordered(streams, ordered.deliveries)
            )
            trace: QueueTrace = ordered
        else:
            source = QueueReference.model_validate(reference).submitted
            trace = QueueTrace.model_validate(candidate)
        if len(set(source)) != len(source) or any(not i or len(i) > 128 for i in source):
            raise ValueError("Require distinct independent request IDs")
        expected = set(source)
        actual = Counter(item.id for item in trace.deliveries)
        return dict(
            complete=trace.closed,
            **order,
            expected=len(source),
            missing=len(expected - actual.keys()),
            unexpected=len(actual.keys() - expected),
            duplicates=sum(n - 1 for n in actual.values()),
            failed=sum(not item.success for item in trace.deliveries),
            late=sum(item.elapsed_ms > plan.limit for item in trace.deliveries),
        )
    if plan.kind == "process":
        scope = ProcessReference.model_validate(reference)
        samples = ProcessTrace.model_validate(candidate)
        times = [s.elapsed_ms for s in samples.samples]
        valid = (
            times[0] == 0
            and times[-1] >= scope.min_duration_ms
            and all(0 < b - a <= scope.max_gap_ms for a, b in zip(times, times[1:], strict=False))
        )
        return dict(
            complete=valid and samples.complete,
            peak_rss_bytes=max(s.rss_bytes for s in samples.samples),
            exit_matches=scope.exit_code == samples.exit_code,
            survivors=samples.survivors,
        )
    baseline = Latency.model_validate(reference)
    result = Latency.model_validate(candidate)
    comparable = (
        baseline.valid
        and not baseline.failed
        and result.valid
        and baseline.profile == result.profile
        and baseline.requests == result.requests
    )
    return dict(
        complete=comparable,
        baseline_us=baseline.p95_us,
        p95_us=result.p95_us,
        failed=result.failed,
        requests=result.requests,
    )


def evidence_requirements(kind: str, reference: Row) -> Row:
    """Keep required observations available when replaying a sealed receipt."""
    if kind == "delivery" and reference.get("handoffs"):
        return dict(handoffs=reference["handoffs"], operations=len(reference["operations"]))
    if kind == "recovery" and reference.get("retry_workers", 1) > 1:
        return dict(retry_workers=reference["retry_workers"], cuts=reference["cuts"])
    return {}


def verdict(plan: Limits, facts: Row, requirements: Row | None = None) -> str:
    if facts["complete"] is not True:
        return "INCONCLUSIVE"
    rules = requirements or {}
    if plan.kind in ("delivery", "outage"):
        from . import delivery_check, outage_check

        if plan.kind == "delivery":
            return delivery_check.verdict(facts, rules)
        return outage_check.verdict(facts)
    if plan.kind == "transfer":
        from .transfer_check import consistent

        return "PASS" if consistent(facts) else "BLOCK"
    if plan.kind == "recovery":
        from .recovery_check import verdict as recovery_verdict

        return recovery_verdict(facts, rules)
    if plan.kind == "reconcile":
        return (
            "PASS"
            if all(facts[k] == 0 for k in ("duplicates", "unexpected", "mismatches"))
            else "BLOCK"
        )
    if plan.kind == "sweep":
        trials = facts["trials"]
        if not 2 <= len(trials) <= 8 or facts["cases"] != len(trials):
            return "INCONCLUSIVE"
        single = plan.model_copy(update={"kind": "mujoco"})
        route = plan.model_copy(update={"kind": "route"})
        routes = [i for i, trial in enumerate(trials, 1) if "required_checkpoints" in trial]
        if facts.get("route_cases", []) != routes:
            return "INCONCLUSIVE"
        gates = [
            verdict(route if i in routes else single, trial) for i, trial in enumerate(trials, 1)
        ]
        if "INCONCLUSIVE" in gates:
            return "INCONCLUSIVE"
        failed = [i for i, gate in enumerate(gates, 1) if gate == "BLOCK"]
        if failed != facts["failed_cases"]:
            return "INCONCLUSIVE"
        return "BLOCK" if failed else "PASS"
    if plan.kind == "sustained":
        return (
            "PASS"
            if facts["failed"] == 0
            and facts["slow_streak"] <= facts["permitted"]
            and facts["slow_windows"] <= facts.get("total_permitted", facts["windows"])
            else "BLOCK"
        )
    if plan.kind in ("resources", "endurance"):
        if plan.kind == "endurance" and facts["longest_high_ms"] > facts["allowed_high_ms"]:
            return "BLOCK"
        ok = (
            facts["peak_rss_bytes"] <= facts["max_peak"]
            and facts["rss_growth_bytes"] <= plan.limit
            and facts["thread_growth"] <= facts["max_threads"]
            and facts["handle_growth"] <= facts["max_handles"]
        )
        return "PASS" if ok else "BLOCK"
    if plan.kind == "route":
        times = facts["checkpoint_ticks"]
        deadlines = facts["deadlines"]
        if (
            not deadlines
            or len(deadlines) != facts["required_checkpoints"]
            or times != sorted(set(times))
        ):
            return "INCONCLUSIVE"
        if len(times) != len(deadlines) or any(
            t <= 0 or t > d for t, d in zip(times, deadlines, strict=True)
        ):
            return "BLOCK"
        return verdict(plan.model_copy(update={"kind": "mujoco"}), facts)
    if plan.kind == "mujoco":
        ok = (
            facts["contacts"] == 0
            and facts["peak_mm_s"] <= facts["speed_limit"]
            and facts["final_mm_s"] <= facts["stop_limit"]
            and facts["final_error_um"] <= plan.limit * 1000
            and not facts["missed_deadline"]
        )
        return "PASS" if ok else "BLOCK"
    if plan.kind in ("motion", "idempotency", "api_shape"):
        from .offline_methods import judge

        return judge(plan.kind, facts, plan.limit)
    if plan.kind in ("queue", "sequence"):
        if plan.kind == "sequence" and facts["reordered_streams"] != 0:
            return "BLOCK"
        ok = all(
            facts[name] == 0 for name in ("missing", "unexpected", "duplicates", "failed", "late")
        )
    elif plan.kind == "process":
        ok = (
            facts["peak_rss_bytes"] <= plan.limit
            and facts["exit_matches"] is True
            and facts["survivors"] == 0
        )
    else:
        ok = (
            not facts["failed"]
            and 100 * facts["p95_us"] <= (100 + plan.limit) * facts["baseline_us"]
        )
    return "PASS" if ok else "BLOCK"


def verified(folder: Path, pin: str) -> Row:
    record = read(folder / "approval.json")
    report = read(folder / "receipt.json")
    policy = Limits.model_validate(record["criteria"]["plan"])
    if (
        record["format"] != policy.format
        or fingerprint(report) != pin
        or report["approval"] != fingerprint(record)
        or report["release"] != "UNDECIDED"
        or verdict(policy, report["facts"]["trace"], record["criteria"]) != report["gate"]
    ):
        raise ValueError("Trace evidence changed")
    return record


def perform(
    plan: Path, folder: Path, approve: str | None, previous: Path | None, previous_sha: str | None
) -> Row:
    root = plan.parent
    if (
        plan.resolve(strict=True) != plan
        or folder.resolve() != folder
        or bool(previous) != bool(previous_sha)
    ):
        raise ValueError("Invalid trace scope")
    scope = Limits.model_validate(read(plan))
    reference = read(root / scope.reference)
    candidate = read(root / scope.candidate)
    if (root / scope.reference).samefile(root / scope.candidate):
        raise ValueError("Independent baseline required")
    criteria = dict(
        root=fingerprint(str(root)),
        plan=scope.model_dump(),
        reference=fingerprint(reference),
        **evidence_requirements(scope.kind, reference),
    )
    if scope.kind in (
        "route",
        "sustained",
        "endurance",
        "sweep",
        "reconcile",
        "transfer",
        "recovery",
        "delivery",
        "outage",
    ):
        criteria["method"] = method_pin(scope)
    if scope.kind in ("motion", "idempotency", "api_shape"):
        import hashlib

        from . import offline_methods

        criteria["method"] = fingerprint(
            [scope.kind, hashlib.sha256(Path(offline_methods.__file__).read_bytes()).hexdigest()]
        )
    if scope.kind in ("resources", "mujoco"):
        import hashlib

        from . import physics_trace, resource_trace

        module = physics_trace if scope.kind == "mujoco" else resource_trace
        if not module.__file__:
            raise ValueError("Missing method path")
        criteria["method"] = fingerprint(
            [
                scope.kind,
                hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                physics_trace.pin() if scope.kind == "mujoco" else None,
            ]
        )
    if previous and previous_sha and verified(previous, previous_sha)["criteria"] != criteria:
        raise ValueError("Changed trace criteria")
    binding = dict(
        format=scope.format, criteria=criteria, parent=previous_sha, subject=fingerprint(candidate)
    )
    digest = fingerprint(binding)
    if approve is None:
        return dict(status="PREVIEW", digest=digest, **binding)
    if approve != digest:
        raise ValueError("Trace changed")
    folder.mkdir(mode=0o700)
    write(folder / "approval.json", binding)
    try:
        facts = observe(scope, reference, candidate)
    except ValueError:
        facts = {"complete": False}
    report = dict(
        approval=digest,
        gate=verdict(scope, facts, criteria),
        release="UNDECIDED",
        facts=dict(trace=facts),
    )
    write(folder / "receipt.json", report)
    return dict(digest=fingerprint(report), **report)


def trace_plan(
    kind: str,
    limit: int,
    connection: Path | None = None,
    reference: str = "reference.json",
    candidate: str = "trace.json",
    project: Path | None = None,
) -> None:
    """Draft checks. Motion and MuJoCo use mm. Resources use bytes of RSS growth."""
    from .connection import selected

    try:
        root = selected(connection, project).bound_project()
        config = Limits.model_validate(
            dict(
                format="trace-check/1",
                kind=kind,
                reference=reference,
                candidate=candidate,
                limit=limit,
            )
        )
        write(root / "testos.json", config.model_dump())
        typer.echo(json.dumps(dict(status="DRAFT", execution="NOT_RUN", plan=config.model_dump())))
    except (OSError, ValueError, KeyError) as exc:
        raise typer.BadParameter("Review local scope, limit and existing plan") from exc
