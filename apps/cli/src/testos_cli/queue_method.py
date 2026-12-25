"""Observe a fresh append-only stream of completion receipts, never consume work."""

from __future__ import annotations

from typing import Any

from . import trace_check
from .local_api import decode

Row = dict[str, Any]


def limits(limit: int) -> trace_check.Limits:
    return trace_check.Limits(
        format="trace-check/1",
        kind="queue",
        reference="expected.json",
        candidate="receipts.json",
        limit=limit,
    )


class Queue:
    def __init__(self, submitted: list[str], limit: int):
        self.expected = submitted
        self.limit = limits(limit)
        self.previous: list[bytes] = []

    def __call__(self, sample: list[bytes] | bytes, index: int) -> Row:
        if (
            not isinstance(sample, list)
            or (index == 1 and sample)
            or sample[: len(self.previous)] != self.previous
        ):
            raise ValueError("Need a fresh append-only batch")
        self.previous = sample
        entries = [decode(raw) for raw in sample]
        closed = bool(entries and entries[-1].get("closed") is True and len(entries[-1]) == 1)
        if closed:
            entries.pop()
        if len(entries) > 128:
            raise ValueError("Too many events")
        facts = trace_check.observe(
            self.limit, dict(submitted=self.expected), dict(closed=closed, deliveries=entries)
        )
        # Report positions in the independently reviewed ID list, never business identifiers.
        seen = [entry["id"] for entry in entries]
        facts["missing_positions"] = [
            i for i, key in enumerate(self.expected, 1) if key not in seen
        ]
        facts["duplicate_positions"] = [
            i for i, key in enumerate(self.expected, 1) if seen.count(key) > 1
        ]
        facts["failed_positions"] = [i for i, e in enumerate(entries, 1) if not e["success"]]
        facts["late_positions"] = [
            i for i, e in enumerate(entries, 1) if e["elapsed_ms"] > self.limit.limit
        ]
        return facts
