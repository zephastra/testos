"""Content-pinned read-only Agent handoff for explicitly executed trusted projects."""

import json
import os
import time
from pathlib import Path
from typing import Any

from .project_scan import fingerprint, scan
from .static_review import METHOD, evaluate_static

Record = dict[str, Any]


def publish_pointer(pending: Path, target: Path) -> None:
    """Retry only the atomic rename on transient Windows sharing violations."""
    if pending.parent != target.parent:
        raise ValueError("Pointer must be staged in the same directory")
    for delay in (0.02, 0.05, 0.1, 0.2, 0):
        try:
            os.replace(pending, target)
            return
        except PermissionError as exc:
            if not delay or getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)


def home(root: Path) -> Path:
    base = Path(os.getenv("TESTOS_PROJECT_HOME", str(Path.home() / ".testos" / "projects")))
    project = fingerprint(str(root.resolve()))
    previous = base.resolve() / project
    return previous if previous.is_dir() else base.resolve() / project[:24]


def checked_plan(root: Path, key: str) -> Path:
    if len(key) != 64 or set(key) - set("0123456789abcdef"):
        raise ValueError("Invalid plan")
    directory = home(root) / key
    if (home(root) / "suites" / key / "plan.json").is_file():
        from .project_suite import checked_suite

        checked_suite(root, key)
        return home(root) / "suites" / key
    if (directory / "runtime.json").is_file():
        from .runtime_review import load

        load(root, key, updating=True)
        return directory
    plan = json.loads((directory / "plan.json").read_text(encoding="utf8"))
    if (
        fingerprint(plan) != key
        or not plan.get("cases")
        or plan["project"] != fingerprint(str(root.resolve()))
    ):
        raise ValueError("Plan changed or no examples")
    return directory


def history(root: Path, key: str) -> list[Record]:
    directory = checked_plan(root, key)
    items: list[Record] = []
    old: set[int] = set()
    ever: set[int] = set()
    previous_differences: set[int] = set()
    seen_differences: set[int] = set()
    for path in sorted(directory.glob("run-*.json"), key=lambda p: p.stat().st_mtime_ns):
        record = json.loads(path.read_text(encoding="utf8"))
        view = record["verification"]
        if (
            view["plan"]["plan_ref"] != key
            or view["evidence_ref"] != path.name
            or record["gate"] != view["gate"]
        ):
            raise ValueError("Mismatched evidence")
        bad = {i for i, r in enumerate(record["cases"], 1) if r["status"] == "BLOCK"}
        uncertain = [i for i, r in enumerate(record["cases"], 1) if r["status"] == "INCONCLUSIVE"]
        passed = {i for i, r in enumerate(record["cases"], 1) if r["status"] == "PASS"}
        differences = {
            i
            for i, r in enumerate(record["cases"], 1)
            if r["status"] == "INCONCLUSIVE"
            and (
                r.get("error") == "Boundary assumption needs confirmation"
                or (r.get("basis") == "sequence-equivalence" and "actual" in r)
            )
        }
        items.append(
            {
                "report": path.name,
                "snapshot": record["snapshot"],
                "gate": record["gate"],
                "blocked": sorted(bad),
                "review": uncertain,
                "differences_cleared": sorted(previous_differences & passed)
                if not record["gap"]
                else [],
                "differences_returned": sorted(
                    (differences & seen_differences) - previous_differences
                )
                if not record["gap"]
                else [],
                "gap": record["gap"],
                "reintroduced": sorted((bad & ever) - old) if not record["gap"] else [],
                "resolved": sorted(old & passed) if not record["gap"] else [],
            }
        )
        if not record["gap"]:
            seen_differences.update(differences)
            previous_differences = (previous_differences - passed) | differences
            ever.update(bad)
            old = (old - passed) | bad
    return items


def latest(root: Path, key: str) -> Record:
    if (
        len(key) == 64
        and not set(key) - set("0123456789abcdef")
        and (home(root) / "suites" / key / "plan.json").is_file()
    ):
        from .project_suite import suite_latest

        return suite_latest(root, key)
    if (
        len(key) == 64
        and not set(key) - set("0123456789abcdef")
        and (home(root) / key / "runtime.json").is_file()
    ):
        from .runtime_review import runtime_latest

        return runtime_latest(root, key)
    directory = checked_plan(root, key)
    plan = json.loads((directory / "plan.json").read_text(encoding="utf8"))
    if plan.get("method") == METHOD:
        data = scan(root)
        result = evaluate_static(root, data, key)
        return {
            "gate": result["gate"],
            "gap": result["gap"],
            "snapshot": data["snapshot"],
            "evidence": result.get("evidence", {}),
        }
    reports = history(root, key)
    if not reports or reports[-1]["snapshot"] != scan(root)["snapshot"]:
        return {
            "gate": "INCONCLUSIVE",
            "gap": "No current evidence. Review and replay the pinned plan.",
        }
    last = reports[-1]
    return {
        "gate": last["gate"],
        "gap": last["gap"],
        "evidence": {
            "criterion": "Python 示例、边界与一致性检查",
            "review_plan": key,
            "report": last["report"],
            "blocked": last["blocked"],
            "review": last["review"],
            "differences_returned": last["differences_returned"],
            "differences_cleared": last["differences_cleared"],
        },
    }
