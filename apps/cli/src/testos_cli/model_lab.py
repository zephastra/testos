"""Self-contained synthetic calibration. No AI client scores or external execution."""

import itertools
import json
import time
from pathlib import Path
from typing import Any

from testos_kernel.machines import compare

Record = dict[str, Any]


def implementation(project: str) -> Record:
    """Build reachable snapshots from a second procedural implementation."""
    if project not in ("refund", "booking"):
        raise ValueError("Unknown project")
    actions = (
        ["pay", "cancel", "refund", "deliver"]
        if project == "refund"
        else ["hold", "confirm", "expire", "reserveB"]
    )
    rows: Record = {}
    todo = [0]
    while todo:
        state = todo.pop()
        key = f"s{state}"
        if key in rows:
            continue
        if project == "refund":
            values = {"net": 99 if state in (1, 2, 3) else 0, "shipped": int(state == 3)}
        else:
            values = {"clientA": state if state < 3 else 0, "clientB": int(state == 3)}
        edges = {}
        for op in actions:
            after = state
            if project == "refund":
                if op == "pay" and state == 0:
                    after = 1
                elif state == 1 and op in ("cancel", "deliver"):
                    after = 2 if op == "cancel" else 3
                elif state == 2 and op == "refund":
                    after = 4
            elif state == 0 and op in ("hold", "reserveB"):
                after = 1 if op == "hold" else 3
            elif state == 1 and op in ("confirm", "expire"):
                after = 2 if op == "confirm" else 0
            todo.append(after)
            edges[op] = f"s{after}"
        rows[key] = {"values": values, "next": edges}
    return {"initial": "s0", "actions": actions, "states": rows}


def fixture(project: str) -> tuple[Record, dict[str, Record], list[str]]:
    if project == "refund":
        actions = ["pay", "cancel", "refund", "deliver"]
        rows = {
            "new": (0, 0, {"pay": "paid"}),
            "paid": (99, 0, {"cancel": "queued", "deliver": "sent"}),
            "queued": (99, 0, {"refund": "closed"}),
            "closed": (0, 0, {}),
            "sent": (99, 1, {}),
        }
        fields = ("net", "shipped")
        faults = {
            "lost_payment": ("s0", "pay", "s0"),
            "late_dispatch": ("s4", "deliver", "s3"),
            "duplicate_refund": ("s4", "refund", "debit"),
        }
        smoke = ["pay", "cancel", "refund"]
    elif project == "booking":
        actions = ["hold", "confirm", "expire", "reserveB"]
        rows = {
            "new": (0, 0, {"hold": "held", "reserveB": "B"}),
            "held": (1, 0, {"confirm": "A", "expire": "expired"}),
            "expired": (0, 0, {"hold": "held", "reserveB": "B"}),
            "A": (2, 0, {}),
            "B": (0, 1, {}),
        }
        fields = ("clientA", "clientB")
        faults = {
            "missing_hold": ("s0", "hold", "s0"),
            "released_confirmed": ("s2", "expire", "s0"),
            "double_booking": ("s3", "confirm", "both"),
        }
        smoke = ["hold", "confirm"]
    else:
        raise ValueError("Unknown fixture")
    states = {
        name: {
            "values": {fields[0]: a, fields[1]: b},
            "next": {op: edges.get(op, name) for op in actions},
        }
        for name, (a, b, edges) in rows.items()
    }
    rule: Record = {"initial": "new", "states": states, "actions": actions}
    variants = {}
    for fault, (source, op, target) in faults.items():
        model = implementation(project)
        if target not in model["states"]:
            values = (-99, 0) if target == "debit" else (2, 1)
            model["states"][target] = {
                "values": dict(zip(fields, values, strict=True)),
                "next": dict.fromkeys(actions, target),
            }
        model["states"][source]["next"][op] = target
        variants[fault] = model
    return rule, variants, smoke


def detects(rule: Record, candidate: Record, path: list[str]) -> bool:
    a, b = rule["initial"], candidate["initial"]
    for op in path:
        a = rule["states"][a]["next"][op]
        b = candidate["states"][b]["next"][op]
        if rule["states"][a]["values"] != candidate["states"][b]["values"]:
            return True
    return False


def benchmark() -> Record:
    rows: list[Record] = []
    for name in ("refund", "booking"):
        rule, versions, smoke = fixture(name)
        paths = list(itertools.product(rule["actions"], repeat=2))
        deep = list(itertools.product(rule["actions"], repeat=4))
        for fault, model in versions.items():
            for stage, sample in (
                ("defect", model),
                ("control", implementation(name)),
                ("regression", model),
            ):
                for repeat in range(3):
                    start = time.perf_counter_ns()
                    simple = detects(rule, sample, smoke)
                    pairs = any(detects(rule, sample, list(p)) for p in paths)
                    duration = time.perf_counter_ns()
                    exhaustive = any(detects(rule, sample, list(p)) for p in deep)
                    comparison = time.perf_counter_ns()
                    result = compare(rule, sample)
                    elapsed = time.perf_counter_ns() - comparison
                    rows.append(
                        {
                            "project": name,
                            "fault": fault,
                            "stage": stage,
                            "repeat": repeat,
                            "smoke": simple,
                            "depth2": pairs,
                            "baseline_ns": duration - start,
                            "depth4": exhaustive,
                            "depth4_ns": comparison - duration,
                            "testos_ns": elapsed,
                            "reproduced": detects(rule, sample, result["path"]),
                            "result": result,
                        }
                    )
    first = [r for r in rows if r["stage"] == "defect" and not r["repeat"]]
    return {
        "scope": "synthetic-models-only",
        "faults": len(first),
        "smoke": sum(r["smoke"] for r in first),
        "depth2": sum(r["depth2"] for r in first),
        "depth4": sum(r["depth4"] for r in first),
        "testos": sum(r["reproduced"] for r in first),
        "clean_blocks": sum(
            r["result"]["gate"] == "BLOCK" for r in rows if r["stage"] == "control"
        ),
        "rows": rows,
    }


def save(folder: Path) -> Path:
    report = benchmark()
    output = folder / str(time.time_ns())
    output.mkdir(parents=True)
    for project in ("refund", "booking"):
        rule, variants, _ = fixture(project)
        for name, data in {"rule": rule, "control": implementation(project), **variants}.items():
            path = output / f"{project}-{name}.json"
            path.write_text(json.dumps(data, indent=2), encoding="utf8")
    file = output / "report.json"
    file.write_text(json.dumps(report, indent=2), encoding="utf8")
    return file
