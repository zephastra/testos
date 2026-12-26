"""Offline telemetry checks, free of network and device access."""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any, Literal

from pydantic import Field

from .state_check import Strict

Row = dict[str, Any]
Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


class Attempts(Strict):
    attempts: list[Key] = Field(min_length=2, max_length=2000)


class Outcome(Strict):
    key: Key
    result: Key


class Recorded(Strict):
    closed: bool
    requests: list[Outcome] = Field(max_length=2000)
    commits: list[Key] = Field(max_length=4000)


def idempotency(reference: Row, candidate: Row, limit: int) -> Row:
    expected = Counter(Attempts.model_validate(reference).attempts)
    observed = Recorded.model_validate(candidate)
    if limit != 0 or max(expected.values()) < 2:
        raise ValueError("Repeat a logical request. Extra commits are never permitted.")
    if not observed.closed or Counter(r.key for r in observed.requests) != expected:
        return dict(complete=False)
    results: dict[str, set[str]] = {}
    for request in observed.requests:
        results.setdefault(request.key, set()).add(request.result)
    commits = Counter(observed.commits)
    return dict(
        complete=True,
        logical_keys=len(expected),
        attempts=len(observed.requests),
        missing=len(expected.keys() - commits.keys()),
        unexpected=len(commits.keys() - expected.keys()),
        duplicates=sum(n - 1 for n in commits.values()),
        inconsistent_results=sum(len(values) != 1 for values in results.values()),
    )


Millimeters = Annotated[int, Field(ge=-(10**6), le=10**6)]


class Point(Strict):
    x: Millimeters
    y: Millimeters


class World(Strict):
    frame: Literal["world-mm"]
    start: Point
    target: Point
    ticks: int = Field(ge=1, le=2000)
    tick_ms: int = Field(ge=1, le=1000)
    max_speed_mm_s: int = Field(ge=1, le=100000)
    clearance_mm: int = Field(ge=1, le=100000)
    obstacles: list[Point] = Field(max_length=32)


class Motion(Strict):
    frame: Literal["world-mm"]
    tick_ms: int = Field(ge=1, le=1000)
    deltas: list[Point] = Field(min_length=1, max_length=2000)


def intersects(start: Point, end: Point, center: Point, radius: int) -> bool:
    # Test the swept disk over the whole segment, including tangencies.
    x, y = end.x - start.x, end.y - start.y
    u, v = center.x - start.x, center.y - start.y
    dot = x * u + y * v
    length = x * x + y * y
    if dot <= 0:
        return u * u + v * v <= radius * radius
    if dot >= length:
        return (u - x) ** 2 + (v - y) ** 2 <= radius * radius
    return (u * y - v * x) ** 2 <= radius * radius * length


def motion(reference: Row, candidate: Row, limit: int) -> Row:
    world = World.model_validate(reference)
    moves = Motion.model_validate(candidate)
    if moves.tick_ms != world.tick_ms or len(moves.deltas) != world.ticks:
        return dict(complete=False)
    pos = world.start
    collisions = overspeed = first = 0
    for i, d in enumerate(moves.deltas, 1):
        end = Point(x=pos.x + d.x, y=pos.y + d.y)
        fast = (d.x**2 + d.y**2) * 1000000 > (world.max_speed_mm_s * world.tick_ms) ** 2
        hit = any(intersects(pos, end, p, world.clearance_mm) for p in world.obstacles)
        collisions += int(hit)
        overspeed += int(fast)
        if not first and (hit or fast):
            first = i
        pos = end
    error = (pos.x - world.target.x) ** 2 + (pos.y - world.target.y) ** 2
    # The world is reconstructed for every playback. No live actuator or random state.
    return dict(
        complete=True,
        ticks=world.ticks,
        elapsed_ms=world.ticks * world.tick_ms,
        collision_steps=collisions,
        speed_violations=overspeed,
        first_violation=first or None,
        final_error_squared_mm=error,
    )


def judge(kind: str, facts: Row, limit: int) -> str:
    if kind == "motion":
        ok = (
            not facts["collision_steps"]
            and not facts["speed_violations"]
            and facts["final_error_squared_mm"] <= limit**2
        )
    elif kind == "idempotency":
        ok = all(
            facts[k] == 0 for k in ("missing", "unexpected", "duplicates", "inconsistent_results")
        )
    elif kind == "api_shape":
        ok = not facts["removed"] and not facts["changed"]
    else:
        raise ValueError("Unsupported trace")
    return "PASS" if ok else "BLOCK"


def shapes(doc: Row) -> dict[tuple[str, str], Row]:
    """Exact compatibility of explicitly supported required JSON shapes only."""
    from .flow_draft import operation

    paths = doc.get("paths")
    if (
        not str(doc.get("openapi", "")).startswith("3.")
        or not isinstance(paths, dict)
        or not paths
        or len(paths) > 128
    ):
        raise ValueError("Need bounded OpenAPI 3 paths")
    result = {}
    for path, methods in paths.items():
        if not isinstance(methods, dict):
            raise ValueError("Methods required")
        for verb, desc in methods.items():
            if verb == "parameters":
                continue
            if verb not in {"get", "post", "put", "patch", "delete"} or not isinstance(desc, dict):
                raise ValueError("Unsupported operation")
            op = operation(path, methods, verb, desc, doc)
            result[path, verb] = {key: op[key] for key in ("body", "fields", "status")}
    if not result:
        raise ValueError("No public operations")
    return result


def api_shape(reference: Row, candidate: Row, limit: int) -> Row:
    if limit:
        raise ValueError("Exact required shapes only")
    a, b = shapes(reference), shapes(candidate)
    changed = sum(a[key] != b[key] for key in a.keys() & b.keys())
    return dict(
        complete=True,
        observed=len(b),
        removed=len(a.keys() - b.keys()),
        added=len(b.keys() - a.keys()),
        changed=changed,
    )
