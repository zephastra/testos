"""Link a reviewed API result and row to a dedicated, closed batch of receipts."""

from __future__ import annotations

import time
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import Field

from . import async_observation as profiles
from . import local_api, state_check, trace_check
from .capability_catalog import registry
from .project_scan import fingerprint

if TYPE_CHECKING:
    from .journey import Suggestion

Row = dict[str, Any]


class Correlation(state_check.Strict):
    response: local_api.Key
    effect: int = Field(ge=1, le=16)
    column: local_api.Key
    cache_column: local_api.Key | None = None


def scalar(value: object) -> str:
    if type(value) not in (int, str) or not str(value).strip():
        raise ValueError("Require a public integer or string")
    return str(value)


def configs(root: Path, pins: Row) -> dict[str, profiles.Profile]:
    settings = {}
    for mode, frozen in pins.items():
        if mode != "queue" and mode != "eventual":
            raise ValueError("Unknown profile")
        selected: profiles.Mode = "queue" if mode == "queue" else "eventual"
        cfg = profiles.configured(root, selected)
        if (
            profiles.bind(root, selected) != frozen
            or fingerprint(cfg.model_dump()) != frozen["profile"]
        ):
            raise ValueError("Observer changed")
        settings[mode] = cfg
    return settings


def matches(response: object, persisted: object, *, server: bool) -> bool:
    # Only server projections have a text wire format. Never coerce the stored key.
    value = scalar(response) if server else response
    return state_check.typed(value) == state_check.typed(persisted)


def bind(root: Path, steps: list[Suggestion], *, server: bool = False) -> Row:
    selected = [(i, s) for i, s in enumerate(steps, 1) if s.correlate]
    if not selected:
        return {}
    if len(selected) != 1:
        raise ValueError("One fresh receipt batch per journey")
    index, step = selected[0]
    rule = step.correlate
    if rule is None or rule.effect > len(step.effects):
        raise ValueError("Unknown effect")
    effect = step.effects[rule.effect - 1]
    expected = step.expect[rule.response]
    if effect.change == "delete" or not matches(expected, effect.row[rule.column], server=server):
        raise ValueError("Response and persisted identity must agree")
    pins = {"queue": profiles.bind(root, "queue")}
    if rule.cache_column:
        pins["eventual"] = profiles.bind(root, "eventual")
    settings = configs(root, pins)
    queue = settings["queue"]
    if (
        queue.submitted != [scalar(expected)]
        or not queue.limit_ms
        or queue.limit_ms > queue.deadline_ms
    ):
        raise ValueError("Require a matching isolated batch and observable deadline")
    if rule.cache_column:
        cache = settings["eventual"]
        if (
            (cache.port, cache.key) == (queue.port, queue.key)
            or cache.expected != scalar(effect.row[rule.cache_column])
            or cache.deadline_ms != queue.deadline_ms
        ):
            raise ValueError(
                "Use a separate matching cache projection and common observation budget"
            )
    linked: Row = dict(step=index, profiles=pins, rule=rule.model_dump())
    if step.stable_ms:
        if step.stable_ms + queue.limit_ms > queue.deadline_ms:
            raise ValueError("Stability window exceeds the approved deadline")
        linked["stable_ms"] = step.stable_ms
    return linked


def baseline(root: Path, pins: Row) -> bool:
    connect = registry().resolve("redis_observer", "observer")
    for mode, cfg in configs(root, pins).items():
        with connect(root, cfg) as read:
            if read() != ([] if mode == "queue" else (cfg.initial or "").encode()):
                return False
    return True


def observe(root: Path, pins: Row, start: int, facts: Row, stable_ms: int = 0) -> tuple[str, str]:
    """A closed batch is the completeness signal. An open batch never proves absence."""
    settings = configs(root, pins)
    q = settings["queue"]
    cache = settings.get("eventual")
    if not q.limit_ms:
        raise ValueError("Missing threshold")
    check = registry().resolve("queue_delivery", "method")(q.submitted, q.limit_ms)
    check([], 1)
    connect = registry().resolve("redis_observer", "observer")
    deadline = start + q.deadline_ms * 1_000_000
    facts.update(samples=0, closed=False, deadline_ms=q.deadline_ms, limit_ms=q.limit_ms)
    with ExitStack() as stack:
        batch = stack.enter_context(connect(root, q))
        value = stack.enter_context(connect(root, cache)) if cache else None
        interval = max(0.02, q.deadline_ms / 48000)
        for i in range(1, 51):
            if time.monotonic_ns() >= deadline:
                break
            sample = batch()
            result = check(sample, i + 1)
            now = time.monotonic_ns()
            if now > deadline:
                break
            elapsed = (now - start + 999999) // 1000000
            facts.update(
                samples=i,
                elapsed_ms=elapsed,
                closed=result["complete"],
                **{k: result[k] for k in ("missing", "unexpected", "failed", "late", "duplicates")},
            )
            if result["missing"] and now - start >= q.limit_ms * 1000000:
                facts["pending_at_limit"] = True
            if result["missing"] == 0:
                facts.setdefault("first_seen_ms", elapsed)
            if result["complete"]:
                if trace_check.verdict(check.limit, result) != "PASS":
                    return "BLOCK", "delivery_mismatch"
                if facts["first_seen_ms"] > q.limit_ms:
                    if not facts.get("pending_at_limit"):
                        return "INCONCLUSIVE", "delivery_time_uncertain"
                    return "BLOCK", "delivery_late"
                current = None
                if value and cache:
                    current = value()
                    if not current or time.monotonic_ns() > deadline:
                        return "INCONCLUSIVE", "cache_unavailable"
                    facts["cache_matched"] = current == (cache.expected or "").encode()
                    if not facts["cache_matched"]:
                        return "BLOCK", "cache_mismatch"
                if stable_ms:
                    # Use the remaining approved samples and deadline, never extend either.
                    closed_at = time.monotonic_ns()
                    until = closed_at + stable_ms * 1_000_000
                    facts.update(stable_ms=stable_ms, stable_observed_ms=0)
                    for j in range(i + 1, 51):
                        remaining = min(deadline, until) - time.monotonic_ns()
                        if remaining > 0:
                            time.sleep(min(interval, remaining / 1e9))
                        if time.monotonic_ns() >= deadline:
                            break
                        later = batch()
                        cache_after = value() if value else None
                        checked = time.monotonic_ns()
                        if checked > deadline:
                            break
                        facts.update(
                            samples=j,
                            elapsed_ms=(checked - start + 999999) // 1000000,
                            stable_observed_ms=(checked - closed_at) // 1000000,
                        )
                        if later != sample:
                            return "BLOCK", "receipt_drift"
                        if value and cache_after != current:
                            facts["cache_matched"] = False
                            return "BLOCK", "cache_drift"
                        if checked >= until:
                            return "PASS", "observed"
                    return "INCONCLUSIVE", "insufficient_stability_window"
                return "PASS", "observed"
            time.sleep(max(0, min(interval, (deadline - time.monotonic_ns()) / 1e9)))
    return "INCONCLUSIVE", "batch_not_closed"
