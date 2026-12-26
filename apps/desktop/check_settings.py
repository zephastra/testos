"""Verify first-run drafting and settings routing in a clean desktop webview fixture."""

from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright


def check() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(viewport=dict(width=1152, height=800))
        page.set_default_timeout(5000)
        calls = []
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def bridge(req: dict[str, Any]) -> dict[str, Any]:
            calls.append(req["op"])
            if req["op"] == "startup":
                return dict(recent=[], history=[], projects="fixture", url="")
            if req["op"] == "update":
                return dict(
                    version="0.2.0-alpha.3",
                    managed=True,
                    checked=1798300800,
                    auto=True,
                    notify=True,
                    background=False,
                    ready=False,
                    builds=[dict(version="0.2.0-alpha.3", active=True)],
                    offer=dict(
                        version="0.2.0-alpha.4",
                        size=23000000,
                        notes="Trial release",
                        sha256="1" * 64,
                    ),
                )
            if req["op"] == "models" and req.get("action") == "save":
                return dict(
                    active="a",
                    savedId="a",
                    items=[
                        dict(id="a", name="Local", model="fixture", url=req["url"], hasKey=False)
                    ],
                )
            if req["op"] == "models":
                return dict(active="", items=[])
            raise ValueError(req["op"])

        page.expose_function("bridge", bridge)
        page.add_init_script("""window.__TAURI_INTERNALS__={};
window.__TAURI__={core:{invoke:(cmd,args)=>cmd==="desktop"?window.bridge(args.request):Promise.resolve({})}}""")
        page.goto(Path("apps/desktop/dist/index.html").resolve().as_uri())

        def click(title: str) -> None:
            page.get_by_role("button", name=title, exact=True).click()

        try:
            page.locator(".os-intent-composer textarea").fill("Draft local test")
            click("开始编辑")
            page.locator(".mission .wf-model-needed").wait_for()
            assert page.locator(".wf-ai textarea").first.input_value() == "Draft local test"
            click("配置模型")
            page.locator(".model-console").wait_for()
            click("关于与更新")
            for theme, width in [("dark", 1152), ("light", 900)]:
                page.set_viewport_size(dict(width=width, height=800))
                page.locator(".os-theme select").select_option(theme)
                page.locator(f'html[data-theme="{theme}"]').wait_for()
                page.locator(".desktop-updates").wait_for()
                assert page.locator(".desktop-updates").evaluate(
                    "el=>el.scrollWidth<=el.clientWidth+1"
                )
                assert not page.locator(".model-console").is_visible()
                assert page.locator(".os-rail > button").evaluate_all(
                    "items=>items.every(b=>b.scrollHeight<=b.clientHeight+1)"
                )
                page.screenshot(path=f"work/settings-{theme}.png", animations="disabled")
            click("模型连接")
            page.get_by_text("Ollama", exact=True).first.click()
            page.locator("#model-name").fill("fixture")
            page.locator("#connection-name").fill("Local")
            click("保存配置")
            page.locator(".model-item").first.wait_for()
            click("返回新建测试")
            assert page.locator(".wf-ai textarea").first.input_value() == "Draft local test"
            assert page.locator(".wf-model-needed").count() == 0
            assert page.get_by_role("button", name="请 AI 起草计划").is_enabled()
            click("有新版本")
            page.locator(".desktop-updates").wait_for()
            assert "ui_tour" not in calls and "workspace_ask" not in calls
            assert not errors, errors
        except Exception:
            print(page.locator("body").inner_text()[:900], errors, calls)
            raise
        finally:
            browser.close()
        print("Fresh install, draft preserved, models, update routing and two themes OK")


if __name__ == "__main__":
    check()
