"""A bounded, read-only sampler and comparison against an independent resource budget."""

from __future__ import annotations

import importlib
import json
import time
from pathlib import Path
from statistics import median_low

import typer
from pydantic import Field

from .local_retest import write
from .project_scan import fingerprint
from .trace_check import Row, Sample, Strict


class Budget(Strict):
    profile: str = Field(pattern="^[0-9a-f]{64}$")
    warmup_ms: int = Field(ge=0)
    min_duration_ms: int = Field(gt=0)
    max_gap_ms: int = Field(gt=0)
    peak_rss_bytes: int = Field(gt=0)
    thread_growth: int = Field(ge=0)
    handle_growth: int = Field(ge=0)


class Reading(Sample):
    threads: int = Field(gt=0)
    handles: int = Field(ge=0)


class Series(Strict):
    profile: str = Field(pattern="^[0-9a-f]{64}$")
    complete: bool
    single_process: bool
    samples: list[Reading] = Field(max_length=4096)


def observe(reference: Row, candidate: Row, limit: int) -> Row:
    budget = Budget.model_validate(reference)
    data = Series.model_validate(candidate)
    post = [s for s in data.samples if s.elapsed_ms >= budget.warmup_ms]
    if (
        not data.complete
        or not data.single_process
        or budget.profile != data.profile
        or len(post) < 9
        or data.samples[0].elapsed_ms != 0
        or post[-1].elapsed_ms - post[0].elapsed_ms < budget.min_duration_ms
        or any(
            not 0 < b.elapsed_ms - a.elapsed_ms <= budget.max_gap_ms
            for a, b in zip(data.samples, data.samples[1:], strict=False)
        )
    ):
        return {"complete": False}
    n = len(post) // 3

    def growth(key: str) -> int:
        values = [int(getattr(s, key)) for s in post]
        return int(median_low(values[-n:]) - median_low(values[:n]))

    return dict(
        complete=True,
        samples=len(post),
        duration_ms=post[-1].elapsed_ms - post[0].elapsed_ms,
        peak_rss_bytes=max(s.rss_bytes for s in data.samples),
        rss_growth_bytes=growth("rss_bytes"),
        thread_growth=growth("threads"),
        handle_growth=growth("handles"),
        max_peak=budget.peak_rss_bytes,
        max_threads=budget.thread_growth,
        max_handles=budget.handle_growth,
    )


def sample_process(
    pid: int,
    output: Path,
    profile: str,
    samples: int = 15,
    interval_ms: int = 100,
    confirm: bool = False,
    budget_seconds: int = 3600,
) -> None:
    """Collect RSS, thread and handle counts for one explicitly chosen local process."""
    try:
        if (
            not (
                0 < pid < 2**31
                and 9 <= samples <= 4096
                and 50 <= interval_ms <= 60000
                and 1 <= budget_seconds <= 86400
                and (samples - 1) * interval_ms <= budget_seconds * 1000
            )
            or output.exists()
        ):
            raise ValueError("Invalid sampling scope")
        series = Series(profile=profile, complete=False, single_process=False, samples=[])
        if not confirm:
            typer.echo(
                json.dumps(
                    dict(
                        status="PREVIEW",
                        pid=pid,
                        samples=samples,
                        interval_ms=interval_ms,
                        budget_seconds=budget_seconds,
                        scheduled_ms=(samples - 1) * interval_ms,
                        profile=profile,
                    )
                )
            )
            return
        reason = "process_unavailable"
        ps = importlib.import_module("psutil")
        try:
            proc = ps.Process(pid)
            start = last = time.monotonic_ns()
            for i in range(samples):
                if i:
                    # Never manufacture missing readings or compress subsequent samples.
                    # Record the actual gap. The approved budget decides its validity.
                    due = last + interval_ms * 1000000
                    time.sleep(max(0, due - time.monotonic_ns()) / 1000000000)
                last = time.monotonic_ns()
                elapsed = (last - start) // 1000000 if i else 0
                if proc.children():
                    reason = "children_detected_select_worker"
                    break
                if elapsed > budget_seconds * 1000:
                    reason = "time_budget"
                    break
                row = Reading(
                    elapsed_ms=elapsed,
                    rss_bytes=proc.memory_info().rss,
                    threads=proc.num_threads(),
                    handles=proc.num_handles() if hasattr(proc, "num_handles") else proc.num_fds(),
                )
                if not proc.is_running() or proc.status() == ps.STATUS_ZOMBIE:
                    break
                series.samples.append(row)
            if len(series.samples) == samples:
                if proc.children():
                    reason = "children_detected_select_worker"
                elif proc.is_running():
                    series.complete = True
                    series.single_process = True
        except KeyboardInterrupt:
            reason = "interrupted"
            series.complete = False
        except (ps.Error, OSError, ValueError):
            series.complete = False
        record = series.model_dump()
        write(output, record)
        typer.echo(
            json.dumps(
                dict(
                    status="RECORDED" if series.complete else "INCOMPLETE",
                    reason=None if series.complete else reason,
                    samples=len(series.samples),
                    subject=fingerprint(record),
                )
            )
        )
        if not series.complete:
            raise typer.Exit(2)
    except (ImportError, OSError, ValueError, AttributeError) as exc:
        raise typer.BadParameter(
            "Check psutil, process, profile digest, bounds and new output"
        ) from exc
