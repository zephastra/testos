"""Bounded sampling without data-source or business-specific logic."""

from collections.abc import Callable
from time import monotonic_ns, sleep
from typing import Any

Row = dict[str, Any]
Sample = list[bytes] | bytes


def poll(
    read: Callable[[], Sample], observe: Callable[[Sample, int], Row], deadline_ms: int
) -> Row:
    started = monotonic_ns()
    samples = 0
    last: Row = {}
    reason = "deadline"
    interval = max(50, (deadline_ms + 48) // 49)
    while samples < 50 and monotonic_ns() - started < deadline_ms * 1_000_000:
        samples += 1
        try:
            sample = read()
            now = monotonic_ns() - started
            if now > deadline_ms * 1_000_000:
                break
            last = observe(sample, samples)
            if last["complete"]:
                reason = "complete"
                break
        except (ValueError, TypeError, OSError, OverflowError, RecursionError):
            reason = "invalid_observation"
            break
        sleep(max(0, min(interval / 1000, deadline_ms / 1000 - (monotonic_ns() - started) / 1e9)))
    return dict(
        samples=samples,
        elapsed_ms=(monotonic_ns() - started) // 1_000_000,
        reason=reason,
        observations=last,
    )
