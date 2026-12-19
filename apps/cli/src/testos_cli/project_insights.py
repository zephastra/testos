"""Metadata-only local capability and agent evidence inventory."""

import json
import os
import shutil
from importlib.metadata import entry_points
from importlib.util import find_spec
from pathlib import Path
from typing import Any

from .engine_store import selected_node

Record = dict[str, Any]


def capabilities() -> Record:
    """Read distribution declarations only. Discovery must not load plugin code."""
    try:
        declared = sorted(p.name for p in entry_points(group="testos.drivers"))
    except (ValueError, OSError, TypeError):
        declared = []
    k6 = os.getenv("K6_BIN") or shutil.which("k6")
    return {
        "plugins": declared,
        "git": bool(shutil.which("git")),
        "node": bool(selected_node()),
        "pytest": find_spec("pytest") is not None,
        "k6": bool(k6 and Path(k6).is_file()),
        "playwright": find_spec("playwright") is not None,
    }


def agents(root: Path) -> Record:
    """Summarize local hook events without copying prompts, paths or raw logs."""
    path = root / ".git" / "testos-agent" / "history"
    result: Record = {}
    if not path.is_dir() or path.resolve() != path:
        return result
    for f in sorted(path.glob("*.json"))[-300:]:
        try:
            if not f.is_file() or f.is_symlink() or f.stat().st_size > 1_000_000:
                continue
            event = json.loads(f.read_text(encoding="utf8"))
            name = event["agent"]
            if name not in ("codex", "workbuddy"):
                continue
            gate = event["gate"]
            if gate not in ("PASS", "BLOCK", "INCONCLUSIVE", "CHECKED"):
                continue
            row = result.setdefault(
                name, dict(PASS=0, BLOCK=0, INCONCLUSIVE=0, CHECKED=0, feedback=0)
            )
            row[gate] += 1
            row["feedback"] += int(event.get("continuation_requested") is True)
        except (OSError, ValueError, RecursionError, TypeError, KeyError):
            continue
    return result
