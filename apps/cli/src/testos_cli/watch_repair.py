"""Explicitly authorized one-shot repair watch, never started by a project hook."""

import json
import time
from pathlib import Path
from threading import Event
from typing import Any

from .project_center import inspect
from .project_history import home
from .project_scan import scan
from .project_suite import checked_suite, execute


def follow(
    root: Path, key: str, seconds: int = 120, cancel: Event | None = None
) -> tuple[dict[str, Any], Path]:
    root = root.resolve(strict=True)
    if not 1 <= seconds <= 600:
        raise ValueError("等待时间必须在 1–600 秒内")
    plan = checked_suite(root, key)
    directory = home(root) / "suites" / key
    reports = list(directory.glob("run-*.json"))
    if not reports:
        raise ValueError("请先运行原始回归计划")
    path = max(reports, key=lambda f: f.stat().st_mtime_ns)
    report = json.loads(path.read_text(encoding="utf8"))
    if (
        report["gate"] != "BLOCK"
        or report["changed"]
        or report["plan"] != key
        or report["snapshot"] != plan["snapshot"]
        or report["report"] != path.name
    ):
        raise ValueError("只对已复现的阻断开启一次自动复测")
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if cancel and cancel.is_set():
            raise ValueError("等待已取消")
        snapshot = scan(root)["snapshot"]
        if snapshot == plan["snapshot"]:
            time.sleep(1)
            continue
        time.sleep(0.5)
        info = inspect(
            root, plan["base"] or "HEAD", python=(plan.get("runtime") or {}).get("override")
        )
        if info["snapshot"] != snapshot:
            continue
        revision = info["suite"]["id"]
        current = checked_suite(root, revision)
        if any(current.get(k) != v for k, v in plan.items() if k != "snapshot") or set(
            current
        ) != set(plan):
            raise ValueError("测试、执行器或范围变化，已停止自动复测")
        if time.monotonic() >= until or (cancel and cancel.is_set()):
            break
        return execute(root, revision)
    raise ValueError("等待已结束，未执行新代码")
