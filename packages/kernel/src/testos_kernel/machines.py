"""Bounded differential verification of deterministic, data-only state machines."""

import hashlib
import json
import re
from collections import deque
from typing import Any

Record = dict[str, Any]


def fingerprint(data: Record) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def validate(data: Record) -> Record:
    def names(items: Any, limit: int) -> bool:
        return (
            isinstance(items, (list, dict))
            and 0 < len(items) <= limit
            and all(
                isinstance(x, str) and re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,39}", x) for x in items
            )
        )

    if not isinstance(data, dict) or set(data) != {"actions", "initial", "states"}:
        raise ValueError("Expected actions, initial and states")
    actions, states = data["actions"], data["states"]
    if (
        not isinstance(actions, list)
        or not names(actions, 16)
        or len(actions) != len(set(actions))
        or not isinstance(states, dict)
        or not names(states, 128)
        or not isinstance(data["initial"], str)
        or data["initial"] not in states
    ):
        raise ValueError("Invalid action set or initial state")
    schema = None
    for row in states.values():
        if not isinstance(row, dict) or set(row) != {"values", "next"}:
            raise ValueError("Missing state values or transitions")
        values, edges = row["values"], row["next"]
        if (
            not isinstance(values, dict)
            or not names(values, 16)
            or any(type(v) is not int or abs(v) > 10**12 for v in values.values())
            or (schema is not None and set(values) != schema)
            or not isinstance(edges, dict)
            or set(edges) != set(actions)
            or any(not isinstance(v, str) or v not in states for v in edges.values())
        ):
            raise ValueError("Incomplete or inconsistent state")
        schema = set(values)
    return data


def compare(rule: Record, actual: Record, limit: int = 4096) -> Record:
    validate(rule)
    validate(actual)
    start = (rule["initial"], actual["initial"])
    left, right = rule["states"], actual["states"]
    if set(rule["actions"]) != set(actual["actions"]) or set(left[start[0]]["values"]) != set(
        right[start[1]]["values"]
    ):
        raise ValueError("Action or observation schema mismatch")
    queue = deque([start])
    parents: dict[tuple[str, str], tuple[tuple[str, str], str] | None] = {start: None}
    result: Record = {
        "plan": fingerprint(rule),
        "snapshot": fingerprint(actual),
        "gate": "INCONCLUSIVE",
        "pairs": 0,
        "path": [],
    }
    while queue:
        if result["pairs"] >= limit:
            return {**result, "gap": "State budget exhausted"}
        pair = queue.popleft()
        result["pairs"] += 1
        a, b = left[pair[0]], right[pair[1]]
        if a["values"] != b["values"]:
            path = []
            while (edge := parents[pair]) is not None:
                pair, action = edge
                path.append(action)
            return {
                **result,
                "gate": "BLOCK",
                "path": path[::-1],
                "expected": a["values"],
                "actual": b["values"],
            }
        for action in rule["actions"]:
            child = (a["next"][action], b["next"][action])
            if child not in parents:
                parents[child] = (pair, action)
                queue.append(child)
    return {**result, "gate": "PASS"}
