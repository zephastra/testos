"""Explicit local operations shared by the portable client and paired runner."""
from pathlib import Path
from typing import Any


def browser_info() -> dict[str, Any]:
    """Read package metadata only. A browser launch requires an explicit check."""
    import importlib.util

    from .engine_store import bundled

    present = (
        importlib.util.find_spec("playwright") is not None
        and importlib.util.find_spec("playwright.sync_api") is not None
    )
    version = None
    if present:
        try:
            from playwright._repo_version import __version__
            version = __version__
        except ImportError:
            pass
    return dict(present=present, version=version, bundled=bundled(), versions=[])


def check_browser() -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content("<title>TestOS</title>")
            return {"ok": page.title() == "TestOS", "version": browser.version}
        finally:
            browser.close()


def agents(root: Path, req: dict[str, Any]) -> dict[str, Any]:
    from . import agent_hook as hook
    from .local_check import repository

    root = root.resolve(strict=True)
    if repository(root) != root:
        raise ValueError("请打开 Git 项目根目录")
    action = req["action"]
    status = hook.agent_status(root)
    if action == "agent_status":
        return {**status, "project": root.name}
    if action == "agent_disconnect":
        if not status["connected"] or status["running"] or status["policy"] != req["policy"]:
            raise ValueError("请重新检查项目连接")
        hook.disconnect(root)
        return hook.agent_status(root)
    agent = req.get("agent")
    if action not in ("agent_preview", "agent_apply") or agent not in hook.FILES:
        raise ValueError("未知接入方式")
    if status["status"] != "DISCONNECTED":
        raise ValueError("请先检查并解除原有连接")
    feedback = req.get("feedback") is True

    def configure(apply: bool) -> dict[str, Any]:
        return hook.configure(
            root, [agent], None, None, apply, feedback, workbuddy_desktop=agent == "workbuddy"
        )

    preview = configure(False)
    for name in preview["configs"]:
        path = root / name
        if path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
            raise ValueError("无法使用链接配置")
    digest = hook.digest({
        "preview": preview,
        "before": [
            hook.read(root / name) if (root / name).exists() else None
            for name in preview["configs"]
        ],
    })
    if action == "agent_preview":
        return {**preview, "digest": digest}
    if digest != req["digest"]:
        raise ValueError("配置发生变化，请重新预览")
    configure(True)
    return hook.agent_status(root)
