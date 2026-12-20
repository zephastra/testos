"""Opt-in native Windows regression. Pass a fresh portable distribution and output folder."""

import json
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any, cast

from playwright.sync_api import Page, sync_playwright

here = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=False)
assert (here / "TestOS.exe").is_file()
errors: list[str] = []


@contextmanager
def launch(scenario: str, stage: str, project: Path | None = None) -> Iterator[Page]:
    if sys.platform != "win32":
        raise SystemExit("The native TestOS Alpha check requires Windows and WebView2.")
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 0  # SW_HIDE
    root = out / scenario
    profile = root / "profile"
    profile.mkdir(parents=True, exist_ok=True)
    port_file = profile / "EBWebView" / "DevToolsActivePort"
    env = dict(
        os.environ,
        WEBVIEW2_USER_DATA_FOLDER=str(profile),
        WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=0",
        TESTOS_PROJECT_HOME=str(root / "projects"),
        LOCALAPPDATA=str(root / "local"),
        APPDATA=str(root / "roaming"),
    )
    # Prime only the recent-folder list through the shipped bridge. Never automate the
    # Windows picker, which can remember an unrelated project on the host.
    if project:
        seed = subprocess.run(
            [here / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "bridge.py"],
            input=json.dumps({"op": "inspect", "root": str(project)}).encode(),
            capture_output=True,
            env=env,
            cwd=here,
            check=True,
            timeout=60,
        )
        assert json.loads(seed.stdout)["data"]["suite"]["cases"] > 0
    with sync_playwright() as pw:
        start = time.time()
        proc = subprocess.Popen([here / "TestOS.exe"], env=env, startupinfo=info)
        page = None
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
            assert 0 < port < 65536
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            ctx = browser.contexts[0]
            page = ctx.pages[0] if ctx.pages else ctx.wait_for_event("page")
            page.set_default_timeout(13000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.locator(".os-intent-composer").wait_for(timeout=30000)
            if stage == "fresh":
                assert not records(page)
            yield page
            assert not errors, errors
            print(scenario, stage, "OK", flush=True)
        except Exception:
            if page and not page.is_closed():
                page.screenshot(path=out / f"{scenario}-{stage}-error.png", timeout=4000)
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)


def records(page: Page) -> list[dict[str, Any]]:
    return cast(
        list[dict[str, Any]],
        page.evaluate("""() => Object.keys(localStorage).filter(k=>k.endsWith('.proofs'))
    .flatMap(k=> JSON.parse(localStorage[k])).map(r=>({id:r.id,
    retestOf:r.retestOf, digest:r.digest, statuses:Object.values(r.items).map(i=>i.business)}))"""),
    )


def goal(page: Page, text: str, button: str) -> None:
    composer = page.locator(".os-intent-composer")
    composer.locator("textarea").fill(text)
    composer.locator("button[type=submit]").click()
    page.locator(".mission").wait_for()
    page.locator(".mission-tools").get_by_role("button", name=button, exact=True).click()


def code(missing: bool = False) -> None:
    project = here / "project-example"
    if missing:
        project = out / "source"
        project.mkdir()
        (project / "test_setup.py").write_text(
            "import importlib.metadata\n"
            "def test_version():\n    importlib.metadata.version('not-installed-private-marker')\n"
        )
        (project / "test_module.py").write_text(
            "def test_import():\n    import missing_private_marker\n"
        )
    with launch("missing" if missing else "checkout", "fresh", project) as page:
        page.locator(".os-recent-task").filter(has_text=project.name).first.click()
        page.locator(".pc-drawer > header button").last.click()
        page.locator(".os-rail").get_by_text("首页", exact=True).click()
        goal(page, "代码审查", "代码审查")
        page.locator(".flow-inspector").get_by_text("审查当前项目", exact=False).first.click()
        run = page.get_by_text("审查并运行固定测试", exact=True)
        run.wait_for(timeout=30000)
        assert project.name in page.locator(".flow-inspector").inner_text()

        def click(name: str) -> None:
            page.get_by_text(name, exact=True).first.click()

        click("保存新版本")
        run.click()
        review = page.locator(".wf-review")
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        assert not records(page)
        review.locator("input[type=checkbox]").check()
        click("运行工作流")
        if missing:
            result = page.locator(".wf-result").filter(has_text="缺少包的安装信息").first
            result.wait_for(timeout=60000)
            text = result.inner_text()
            assert "INCONCLUSIVE" in text and "not-installed-private-marker" not in text
            assert text.count("缺少包的安装信息") == 1
            assert text.count("缺少 Python 模块") == 1 and "missing_private_marker" not in text
            page.locator(".os-rail").get_by_text("测试报告", exact=True).click()
            click("查看完整报告")
            proof = page.locator(".px-proof").filter(has_text="缺少包的安装信息").first
            proof.wait_for()
            assert "缺少 Python 模块" in proof.inner_text()
            proof.get_by_text("缺少包的安装信息", exact=False).first.scroll_into_view_if_needed()
            page.screenshot(path=out / "diagnostic.png")
            return
        page.locator(".wf-result").filter(has_text="BLOCK").first.wait_for(timeout=60000)
        click("步骤")
        step = page.locator(".flow-list .step-record").first
        assert step.locator(".step-status").inner_text() == "BLOCK"
        page.screenshot(path=out / "steps.png")
        step.locator(".step-evidence").click()
        page.locator(".flow-inspector").get_by_text("BLOCK", exact=False).first.wait_for()
        click("画布")
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel").get_by_text("预览完整复测", exact=True).click()
        review.locator(".wf-retest").wait_for()
        check = review.locator("input[type=checkbox]")
        assert not check.is_checked()
        check.check()
        click("运行工作流")
        page.locator(".test-start fieldset:not([disabled])").first.wait_for(timeout=60000)
        pair = records(page)
        print(pair)
        latest, first = pair
        assert latest["id"] != first["id"] and latest["retestOf"] == first["id"]
        assert latest["digest"] and latest["digest"] == first["digest"]
        assert all("BLOCK" in r["statuses"] for r in pair)
        (out / "runs.json").write_text(json.dumps(pair, indent=2))
        # Let WebView2 flush storage before killing this process to simulate a restart.
        time.sleep(1)
    with launch("checkout", "restart") as page:
        assert records(page) == pair
        page.locator(".os-rail").get_by_text("测试报告", exact=True).click()
        page.get_by_text("查看完整报告", exact=True).first.wait_for()
        page.get_by_text("查看完整报告", exact=True).first.click()
        page.locator(".px-proof").filter(has_text="BLOCK").first.wait_for()
        page.screenshot(path=out / "history.png")


class Fixture(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self) -> None:
        self.hits.append(self.path)
        text = '<a href="/orders">Orders</a>' if self.path == "/" else "ready"
        blob = (
            "<!doctype html><html lang=en><title>Store</title><main><h1>Home</h1>"
            + text
            + "</main></html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)

    def log_message(self, fmt: str, *args: object) -> None:
        pass


def site(url: str) -> None:
    with launch("website", "fresh") as page:
        goal(page, "检查网站的布局和交互", "检查网站")
        page.locator(".flow-inspector input[type=url]").fill(url)
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel").get_by_text("预览页面发现范围", exact=True).click()
        assert not Fixture.hits
        page.locator(".os-decision[open] .decision-accept").click()
        choices = page.locator(".flow-candidates")
        target = choices.get_by_text("/orders", exact=True)
        target.wait_for(timeout=40000)
        assert "/" in Fixture.hits and "/orders" not in Fixture.hits
        target.click()
        page.get_by_text("预览并执行", exact=True).first.click()
        approve = page.locator(".wf-review input[type=checkbox]")
        assert not approve.is_checked() and "/orders" not in Fixture.hits
        approve.check()
        page.get_by_text("运行工作流", exact=True).click()
        page.locator(".wf-result").filter(has_text="截图索引").first.wait_for(timeout=60000)
        assert "/orders" in Fixture.hits
        assert "OBSERVED" in page.locator(".wf-result").first.inner_text()
        page.locator(".os-rail").get_by_text("测试报告", exact=True).click()
        page.get_by_text("查看完整报告", exact=True).first.click()
        page.locator(".px-proof .pc-images button").first.click()
        img = page.locator(".pc-images img").first
        img.wait_for()
        assert img.evaluate("async e=>{await e.decode();return e.naturalWidth>0}")
        page.screenshot(path=out / "image.png")


def performance(url: str) -> None:
    with launch("load", "fresh") as page:
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="性能测试").click()
        zone = page.locator(".wf-quick")
        zone.locator("input").nth(0).fill(url + "orders")
        zone.locator("input").nth(1).fill("ready")
        users = zone.locator("input[type=number]").first
        users.fill("100")
        preview = page.get_by_text("预览并执行", exact=True).first
        preview.click()
        audit = page.locator(".wf-review")
        audit.get_by_text("本机快速测量支持 1–5", exact=False).wait_for()
        assert not Fixture.hits and not audit.locator("input").count()
        audit.locator("header button").click()
        users.fill("1")
        preview.click()
        audit.locator("input").check()
        page.get_by_text("运行工作流", exact=True).click()
        page.locator(".wf-result").filter(has_text="PASS").first.wait_for(timeout=60000)
        assert Fixture.hits and set(Fixture.hits) == {"/orders"}
        print("100 users denied without requests. Single user hits:", len(Fixture.hits))
        page.screenshot(path=out / "load.png")


def tabs() -> None:
    with launch("tabs", "fresh") as page:
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        bar = page.locator(".wf-tabstrip")
        for i, name in enumerate(["North", "East", "South"]):
            if i:
                bar.get_by_label("新建工作流标签").click()
            page.locator(".wf-document:visible .wf-tile").first.click()
            field = page.locator(".wf-document:visible input[aria-label=工作流名称]").first
            field.fill(name)
            field.blur()
        bar.get_by_text("North").click()
        bar.get_by_label("关闭标签 1").click()
        page.get_by_role("dialog").get_by_text("取消").click()
        assert len(bar.locator("div span").all_text_contents()) == 3
        bar.get_by_label("关闭标签 1").click()
        page.get_by_role("dialog").get_by_text("放弃更改").click()
        assert bar.locator("div span").all_text_contents() == ["East", "South"]
        bar.get_by_text("South").click()
        active = page.locator(".wf-document:visible")
        active.get_by_text("步骤", exact=True).first.click()
        active.locator(".flow-list .step-record").first.wait_for()
        active.get_by_text("画布", exact=True).first.click()
        assert not records(page)
        page.screenshot(path=out / "tabs.png")


for case in sys.argv[3:] or ["code", "missing", "site", "tabs", "performance"]:
    if case in {"code", "missing"}:
        code(case == "missing")
    elif case == "tabs":
        tabs()
    else:
        Fixture.hits.clear()
        with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                {"site": site, "performance": performance}[case](
                    f"http://127.0.0.1:{server.server_port}/"
                )
            finally:
                server.shutdown()
