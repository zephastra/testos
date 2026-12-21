"""Bounded local load plans. Only the operator chooses the public GET and success marker."""

from __future__ import annotations

import json
import math
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from typing import Any
from uuid import uuid4

import typer
from testos_contracts import ExecutionRequest, PerformanceScenario, RunObservations
from testos_driver_sdk import DriverContext
from testos_kernel.validity import performance_validity
from testos_kernel.verdict import decide

from .project_history import home
from .project_scan import fingerprint

Record = dict[str, Any]


class LoadGuard(Event):
    """Bound local output even on interrupted long measurements."""

    def __init__(self, folder: Path):
        super().__init__()
        self.folder = folder
        self.last: datetime | None = None
        self.reason = ""

    def is_set(self) -> bool:
        now = datetime.now(UTC)
        if self.last is None or (now - self.last).total_seconds() >= 1:
            self.last = now
            points = self.folder / "points.json"
            if shutil.disk_usage(self.folder).free < 128 * 1024**2 or (
                points.exists() and points.stat().st_size > 96 * 1024**2
            ):
                self.reason = "Insufficient disk space or output budget exceeded"
                self.set()
        return super().is_set()


def profile(kind: str, peak: int, seconds: int) -> tuple[list[Record], int]:
    """Return the k6 transitions and the start of the constant peak window."""
    if type(peak) is not int or not 1 <= peak <= 5:
        raise ValueError("Choose 1 to 5 virtual users")
    if type(seconds) is not int or not 4 <= seconds <= (1800 if kind == "soak" else 30):
        raise ValueError("Choose 4–30 seconds or explicitly select soak for up to 1800")
    stages: list[Record] = []

    def stage(length: int, users: int) -> None:
        stages.append({"duration": f"{length}s", "target": users})

    offset = 0
    if kind in {"step", "spike", "stress"}:
        if peak < 2:
            raise ValueError("A variable load needs at least 2 users")
        stage(3, 1)
        offset = 3
        if kind == "spike":
            stage(1, peak)
            offset += 1
        elif kind == "stress":
            stage(2 * (peak - 1), peak)
            offset += 2 * (peak - 1)
        else:
            for level in range(2, peak + 1):
                stage(1, level)
                offset += 1
                if level < peak:
                    stage(3, level)
                    offset += 3
    elif kind not in {"steady", "soak"}:
        raise ValueError("Choose steady, step, spike, stress or soak")
    stage(seconds, peak)
    if offset:
        stage(1, 1)
        stage(3, 1)
    return stages, offset


def build(
    url: str, marker: str, kind: str, peak: int, seconds: int, p95_ms: int | None
) -> PerformanceScenario:
    from .quick_performance import local_path

    path = local_path(url)
    if not re.fullmatch(r"[\w .-]{1,60}", marker) or not marker.strip():
        raise ValueError("Provide a non-empty public marker")
    stages, offset = profile(kind, peak, seconds)
    # The requested response assertion is separate from a latency objective.
    checks = [dict(metric="workflow_failed", expression="rate<=0")]
    if p95_ms is not None:
        if type(p95_ms) is not int or not 1 <= p95_ms <= 60000:
            raise ValueError("Invalid P95 target")
        checks.append(dict(metric="operation_probe", expression=f"p(95)<{p95_ms}"))
    return PerformanceScenario.model_validate(
        dict(
            id="local-load-v1",
            environment="local",
            target="loopback",
            target_url=url,
            authorization="local-reviewed-get",
            stages=stages,
            slo=checks,
            measurement=dict(
                start_after_seconds=offset, steady_state_seconds=seconds, min_samples=peak * 2
            ),
            driver_options=dict(
                **({"receipt_clock": "response-v1"} if offset else {}),
                min_workflows=peak * 2,
                min_participating_vus=peak,
                operations=[dict(id="probe", path=path, contains=marker)],
            ),
        )
    )


def assess(plan: PerformanceScenario, obs: RunObservations) -> Record:
    validity = performance_validity(plan, obs)
    checks = [s for s in plan.slo if s.metric == "workflow_failed"]
    latency = [s for s in plan.slo if s.metric != "workflow_failed"]
    required = (
        "workflow_failed.rate",
        "operation_probe.p95",
        "http_req_failed.rate",
        "operation_probe.count",
        "http_req_duration.p95",
    )
    missing = any(
        k not in obs.metrics or not math.isfinite(obs.metrics[k]) or obs.metrics[k] < 0
        for k in required
    )
    if (
        missing
        or obs.metrics.get("operation_probe.count") != obs.request_count
        or obs.metrics.get("workflow_completed.count") != obs.request_count
        or obs.metrics.get("workflow_failed.rate") != obs.metrics.get("operation_probe.rate")
        or obs.metrics["workflow_failed.rate"] > 1
        or obs.metrics["http_req_failed.rate"] > obs.metrics["workflow_failed.rate"]
        or obs.metrics["operation_probe.p95"] != obs.metrics["http_req_duration.p95"]
        or obs.steady_state_seconds != plan.steady_state_seconds
        or not checks
    ):
        return dict(
            validity="INVALID",
            response="NOT_ASSESSED",
            performance="NOT_ASSESSED",
            gate="INCONCLUSIVE",
            reasons=["Missing or incomplete operation evidence"],
        )
    business = decide(obs, checks, validity)
    timing = decide(obs, latency, validity) if latency else None
    reasons = list(business.reasons if business.outcome.value != "PASS" else ())
    if timing is None:
        reasons.append("Latency measured only. No P95 objective was supplied.")
    elif timing.outcome.value != "PASS":
        reasons.extend(timing.reasons)
    functional = business.outcome.value
    outcome = timing.outcome.value if timing else "NOT_ASSESSED"
    gate = "INCONCLUSIVE"
    if "FAIL" in (functional, outcome):
        gate = "BLOCK"
    elif functional == outcome == "PASS":
        gate = "PASS"
    return dict(
        validity=validity.validity.value,
        response=functional,
        performance=outcome,
        gate=gate,
        reasons=list(dict.fromkeys(reasons)),
    )


def run(root: Path, plan: PerformanceScenario, kind: str, approved: str) -> Record:
    from testos_k6.driver import K6Driver
    from testos_k6.plugin import K6Adapter
    from testos_k6.runner import K6Runner

    from .quick_performance import bind_engine, local_path

    target = str(plan.target_url)
    local_path(target)
    adapter = K6Adapter(K6Driver(K6Runner(isolated=True, capture_cpu=kind == "soak")))
    spec = plan.model_dump(mode="json", exclude={"created_at"})
    request = ExecutionRequest(kind="performance", spec=spec)
    adapter.validate(request)
    engine = bind_engine(adapter)
    binding = dict(
        format="local-load/2" if kind == "soak" else "local-load/1",
        output_budget_mib=96,
        minimum_free_mib=128,
        project=fingerprint(str(root.resolve())),
        profile=kind,
        engine=engine,
        spec=spec,
    )
    digest = fingerprint(binding)
    if not approved:
        return dict(
            status="PREVIEW",
            digest=digest,
            profile=kind,
            project=str(root.resolve()),
            url=target,
            stages=spec["stages"],
            duration_seconds=plan.total_duration_seconds,
            measurement=spec["measurement"],
            engine=engine["version"],
            operation=plan.driver_options["operations"],
            expected="Every measured GET returns 2xx and contains the public marker",
            latency=spec["slo"][1:] or "Observation only. No performance acceptance.",
            next="Review target and load. Repeat with --approve <digest> to run.",
        )
    if approved != digest:
        raise ValueError("Plan, project or engine changed. Review the preview again.")

    def authorize(value: str) -> None:
        if value != target:
            raise PermissionError("Outside approved target")

    rid = uuid4().hex
    folder = home(root) / "performance" / rid
    folder.mkdir(parents=True, exist_ok=False)
    guard = LoadGuard(folder)
    context = DriverContext(
        cancel_event=guard,
        run_id=rid,
        workdir=folder,
        authorize_url=authorize,
        deadline=datetime.now(UTC) + timedelta(seconds=plan.total_duration_seconds + 15),
    )
    report: Record = dict(
        id=rid,
        started=datetime.now(UTC).isoformat(),
        plan=digest,
        profile=kind,
        release="UNDECIDED",
        gate="INCONCLUSIVE",
        validity="INVALID",
        response="NOT_ASSESSED",
        performance="NOT_ASSESSED",
    )
    (folder / "plan.json").write_text(json.dumps(binding, allow_nan=False), encoding="utf8")
    try:
        if guard.is_set():
            raise ValueError(guard.reason)
        adapter.prepare(context)
        try:
            if bind_engine(adapter) != engine:
                raise ValueError("Engine changed before start")
            result = adapter.execute(context, request)
            if result.error or result.performance is None:
                raise ValueError("k6 did not finish")
            obs = result.performance
            status = assess(plan, obs)
            if not all(math.isfinite(v) for v in obs.metrics.values()):
                raise ValueError("Non-finite metrics")
            if kind == "soak":
                from .local_soak import generator, timeline

                series = timeline(folder / "points.json", plan, obs)
                series["generator"] = generator(folder / "generator.json", plan, obs)
                report["timeline"] = series
                if series["missing_windows"]:
                    status.update(
                        validity="INVALID",
                        response="NOT_ASSESSED",
                        performance="NOT_ASSESSED",
                        gate="INCONCLUSIVE",
                        reasons=["Missing soak windows", *status["reasons"]],
                    )
            report.update(status, observations=obs.model_dump(mode="json"))
        finally:
            adapter.cleanup(context)
    except (KeyboardInterrupt, Exception) as exc:
        report.update(
            gate="INCONCLUSIVE",
            validity="INVALID",
            performance="NOT_ASSESSED",
            response="NOT_ASSESSED",
            reasons=[guard.reason or type(exc).__name__ + " during execution"],
        )
    report["finished"] = datetime.now(UTC).isoformat()
    with (folder / "report.json").open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    return {**report, "sha": fingerprint(report), "folder": str(folder)}


def performance(
    url: str,
    contains: str = typer.Option(..., help="Public marker required on each measured 2xx GET."),
    profile: str = typer.Option("steady", help="steady, step, spike, stress or soak"),
    users: int = typer.Option(1, min=1, max=5),
    seconds: int = typer.Option(6, help="Peak measurement window in seconds."),
    segments: int = typer.Option(1, min=1, max=4, help="Separate approved soak segments."),
    p95_ms: int | None = typer.Option(None, "--p95-ms", min=1, max=60000),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = typer.Option("", help="Approved digest from the exact preview."),
) -> None:
    """Preview or run a bounded GET against a trusted local test server on 127.0.0.1."""
    try:
        plan = build(url, contains, profile, users, seconds, p95_ms)
        if segments == 1:
            result = run(project, plan, profile, approve)
        else:
            if profile != "soak":
                raise ValueError("Segments require the soak profile")
            from .local_series import collect

            result = collect(project, plan, segments, approve)
    except ImportError as exc:
        typer.echo("Install the TestOS k6 driver to use this command.", err=True)
        raise typer.Exit(2) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        typer.echo(f"INCONCLUSIVE: {str(exc).splitlines()[0]}", err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    if approve:
        raise typer.Exit({"PASS": 0, "BLOCK": 1}.get(result["gate"], 2))
