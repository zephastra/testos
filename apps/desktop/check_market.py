"""Opt-in two-release test of the real Windows app, with an isolated WebView2 profile."""

import json
import os
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = b"<!doctype html><html lang=en><title>QA</title><main><h1>TestOS</h1></main></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


exe = Path(sys.argv[1]).resolve() / "TestOS.exe"
stage = int(sys.argv[2])
assert stage in (1, 2)
profile = exe.parent.parent / ("registry-test-" + exe.parent.name)
profile.mkdir(exist_ok=True)
port_file = profile / "EBWebView" / "DevToolsActivePort"
env = dict(
    os.environ,
    WEBVIEW2_USER_DATA_FOLDER=str(profile),
    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=0",
    TESTOS_PROJECT_HOME=str(profile / "projects"),
    LOCALAPPDATA=str(profile / "local"),
    APPDATA=str(profile / "roaming"),
)
with sync_playwright() as pw:
    start = time.time()
    proc = subprocess.Popen([exe], env=env)
    try:
        for _ in range(300):
            if (
                port_file.exists()
                and port_file.stat().st_mtime >= start - 0.1
                and port_file.read_text().strip()
            ):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("No isolated WebView2 port")
        port = int(port_file.read_text().splitlines()[0])
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.wait_for_event("page")
        page.set_default_timeout(18000)
        page.on("console", lambda m: print("WebView", m.text[:250]) if m.type == "error" else None)
        page.on(
            "requestfailed",
            lambda r: print("Registry error", r.failure) if "/registry/" in r.url else None,
        )
        page.on("response", lambda r: print(r.status, r.url) if "/registry/" in r.url else None)
        rail = page.locator(".os-rail")
        rail.get_by_text("扩展中心", exact=True).click()
        center = page.locator(".ext-center")

        def refresh() -> None:
            center.get_by_text("刷新市场", exact=True).click()
            page.locator('[data-registry="online"]').wait_for()
            print(center.locator("[data-registry]").inner_text())

        def current() -> list[str]:
            return list(
                page.evaluate("""()=>Object.keys(localStorage)
                .filter(k=>k.endsWith('.extensions.1'))
                .flatMap(k=>JSON.parse(localStorage[k])).map(s=>s.current.manifest.version)""")
            )

        def proofs() -> list[str]:
            return list(
                page.evaluate("""()=>Object.keys(localStorage)
                .filter(k=>k.endsWith('.proofs'))
                .flatMap(k=>JSON.parse(localStorage[k])).map(s=>s.id)""")
            )

        detail = page.locator(".ext-detail[open]")

        def act(name: str) -> None:
            detail.get_by_text(name, exact=True).click()
            page.locator(".decision-accept").click()
            detail.get_by_text(name + " · 已完成", exact=True).wait_for()

        refresh()
        browser_row = center.locator('[data-package="testos.browser"]')
        if stage == 1:
            assert not current()
            browser_row.locator(".dc-manage").click()
            act("安装")
            assert current() == ["1.0.0"]
            detail.locator(".ext-recipe").filter(has_text="窄屏适配检查").locator("button").click()
            with ThreadingHTTPServer(("127.0.0.1", 0), Site) as site:
                Thread(target=site.serve_forever, daemon=True).start()
                try:
                    page.locator(".flow-inspector input[type=url]").fill(
                        f"http://127.0.0.1:{site.server_port}/"
                    )
                    page.get_by_text("预览并执行", exact=True).first.click()
                    review = page.locator(".wf-review")
                    review.locator("input").check()
                    review.get_by_text("运行工作流", exact=True).click()
                    page.locator(".wf-result").first.wait_for(timeout=60000)
                    page.locator(".test-start fieldset:not([disabled])").first.wait_for(
                        timeout=60000
                    )
                    record = page.evaluate("""()=>Object.keys(localStorage)
                        .filter(k=>k.endsWith('.proofs'))
                        .flatMap(k=>JSON.parse(localStorage[k]))[0]""")
                    node = record["plan"][0]
                    result = record["items"][node["id"]]
                    print(
                        node["origin"],
                        result["state"],
                        result.get("verdict"),
                        result.get("output", {}).get("loaded"),
                    )
                    assert node["origin"].startswith("testos.browser@1.0.0/mobile#")
                    assert result["output"]["loaded"] > 0 and result["hash"] and proofs()
                    (profile / "run.json").write_text(json.dumps(proofs()))
                finally:
                    site.shutdown()
        else:
            assert current() == ["1.0.0"]
            center.locator(".dc-tabs button").filter(has_text="更新").click()
            browser_row.locator(".dc-manage").click()
            act("更新")
            assert current() == ["1.1.0"]
            detail.get_by_text("暗色页面控件核验", exact=True).wait_for()
            page.screenshot(path="work/market-update.png")
            detail.get_by_text("切换版本 · 1.0.0").click()
            page.locator(".decision-accept").click()
            detail.get_by_text("切换版本 · 1.1.0").wait_for()
            assert current() == ["1.0.0"]
            act("卸载")
            assert not current() and proofs() == json.loads((profile / "run.json").read_text())
        print("Native catalog OK", stage)
    finally:
        if "page" in globals() and not page.is_closed():
            page.screenshot(path=f"work/market-native-{stage}.png", timeout=5000)
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
