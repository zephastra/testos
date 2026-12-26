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

import desk_samples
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
    # Windows picker on a host. check_picker.py covers it in a disposable VM.
    if project:
        seed = subprocess.run(
            [here / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"],
            input=json.dumps({"op": "inspect", "root": str(project)}).encode(),
            capture_output=True,
            env=env,
            cwd=here,
            check=True,
            timeout=60,
        )
        cases = json.loads(seed.stdout)["data"]["suite"]["cases"]
        if scenario == "sequence":
            assert cases == 0  # An isolated form workflow does not require a project test suite.
        else:
            assert cases > 0
    with sync_playwright() as pw:
        start = time.time()
        proc = subprocess.Popen([here / "TestOS.exe"], env=env, startupinfo=info)
        page = None
        try:
            for _ in range(300):
                if proc.poll() is not None:
                    raise RuntimeError(f"EXE quit before WebView2 ({proc.returncode:#x})")
                if (
                    port_file.exists()
                    and port_file.stat().st_mtime >= start - 0.1
                    and port_file.read_text().strip()
                ):
                    break
                time.sleep(0.1)
            else:
                state = "profile created" if port_file.parent.is_dir() else "no profile"
                raise RuntimeError(f"No isolated WebView2 port ({state}). Check runtime and CDP.")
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
    project = out / "samples" / "project-example"
    if not missing:
        desk_samples.create(project.parent)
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
    incomplete = False

    def do_GET(self) -> None:
        self.hits.append(self.path)
        text = '<a href="/orders">Orders</a>' if self.path == "/" else "ready"
        blob = (
            "<!doctype html><html lang=en><title>Store</title><main><h1>Home</h1>"
            + text
            + "</main></html>"
        ).encode()
        if self.path == "/start":
            blob = (
                b"<!doctype html><html lang=en><title>Example</title>"
                b"<main><label>Find<input></label></main>"
            )
        elif self.path == "/constraints":
            blob = (
                b"<!doctype html><html lang=en><title>Fields</title><main>"
                b'<label>Size<input type="number" min="1" max="6" required></label>'
                b'<a href="/start">Find</a></main></html>'
            )
        elif self.path == "/records":
            blob = b'{"data":[1]}' if self.incomplete else b'{"data":[1,2]}'
        self.send_response(200)
        mime = "application/json" if self.path == "/records" else "text/html"
        self.send_header("Content-Type", mime)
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


def state_map(url: str) -> None:
    with launch("state-map", "fresh") as page:
        goal(page, "检查网页输入与操作", "检查网站")
        pane = page.locator(".flow-inspector")
        pane.locator("input[type=url]").fill(url + "constraints")
        pane.locator(".wf-map-mode input").check()
        for expanded in (False, True):
            pane.get_by_text("发现页面与控件", exact=True).click()
            confirm = page.locator(".os-decision[open] .decision-accept")
            confirm.wait_for()
            assert "/start" not in Fixture.hits and (expanded or not Fixture.hits)
            confirm.click()
            summary = pane.locator(".wf-map-summary")
            summary.wait_for(timeout=50000)
            assert "采集缺口 0" in summary.inner_text(), summary.inner_text()
            if not expanded:
                assert "/start" not in Fixture.hits
                pane.get_by_text("加入候选页面并重新核对").first.click()
                summary.wait_for(state="hidden")
            else:
                assert "/start" in Fixture.hits
                assert "已加载 2/2" in summary.inner_text()
                for theme in ("light", "dark"):
                    page.locator(".os-theme select").select_option(theme)
                    summary.scroll_into_view_if_needed()
                    assert summary.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                    page.screenshot(path=out / f"inventory-{theme}.png", animations="disabled")
                pane.get_by_text("加入可逆检查").first.click()
        page.get_by_text("预览并执行", exact=True).first.click()
        approve = page.locator(".wf-review input[type=checkbox]")
        assert not approve.is_checked() and not records(page)
        approve.check()
        page.get_by_text("运行工作流", exact=True).click()
        report = page.locator(".wf-result").filter(has_text="已执行交互").first
        report.wait_for(timeout=60000)
        assert "已执行交互 2" in report.inner_text(), report.inner_text()
        assert "OBSERVED" in report.inner_text()
        page.screenshot(path=out / "map.png")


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
        assert zone.get_by_label("P95 上限").input_value() == ""
        zone.get_by_label("P95 上限").fill("3000")
        preview.click()
        audit.locator("input").check()
        page.get_by_text("运行工作流", exact=True).click()
        page.locator(".wf-result").filter(has_text="延迟 PASS").first.wait_for(timeout=60000)
        assert Fixture.hits and set(Fixture.hits) == {"/orders"}
        print("100 users denied without requests. Single user hits:", len(Fixture.hits))
        page.screenshot(path=out / "load.png")



def sequence(generated: bool = False, guided: bool = False) -> None:
    import asyncio
    import shutil
    import sqlite3
    from contextlib import closing
    from unittest.mock import patch

    from testos_cli.form_check import check, read_result
    from testos_cli.form_workflow import register
    from testos_cli.local_fixture import Fixture as Copy
    from testos_cli.local_fixture import create
    from testos_cli.mcp_server import create_server
    from testos_contracts.form import FormSequence

    project = out / "form-demo"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    source = Path(__file__).resolve().parents[2] / "testing/form_example"
    adapter = project / "harness.py"
    shutil.copyfile(source / "lifecycle.py", adapter)
    seed = project / "seed.db"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript(
            "CREATE TABLE samples(id INTEGER PRIMARY KEY,score INTEGER);"
            "INSERT INTO samples VALUES(1,2),(2,3);"
        )
    with patch.dict(os.environ, {"TESTOS_PROJECT_HOME": str(out / "sequence/projects")}):
        key = create(project, seed, create(project, seed, "")["digest"])["fixture"]
        if generated:
            from testos_cli.form_planner import observe
            from testos_contracts.form_shape import Binding

            binding = Binding(
                source="reviewed_v1", role="editor", entry="/home", result="/overview",
                readback="/summary", api_field=["sum"], metric="total", table="samples",
                key="id", column="score",
                pages={"create": "/new", "update": "/edit", "delete": "/remove"},
            )
            args = project, adapter.name, key, binding
            assert observe(*args, observe(*args)["digest"])["recovery"] == "UNCHANGED"
        else:
            plan = FormSequence.model_validate_json((source / "sequence.json").read_bytes())
            ref = register(project, check(project, plan, adapter, key, ""))
        with launch("sequence", "fresh", project) as page:
            page.locator(".os-recent-task").filter(has_text=project.name).first.click()
            page.locator(".pc-drawer > header button").last.click()
            page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
            page.locator(".wf-tile").filter(has_text="联合验证").click()
            panel = page.locator(".wf-local")
            panel.get_by_label("配置方式").select_option("sequence")
            if guided:
                wizard = panel.locator(".wf-guided")
                wizard.locator("summary").click()
                assert wizard.get_by_label("操作范围").input_value() == "create"
                wizard.get_by_label("操作范围").select_option("delete")
                wizard.get_by_text("预览建议步骤").click()
                attach = wizard.get_by_text("核对并绑定明细计划")
                attach.wait_for()
                assert attach.is_disabled() and wizard.locator("li").count() == 3
                wizard.get_by_label("每条修改次数").select_option("2")
                assert not attach.count()
                wizard.get_by_text("预览建议步骤").click()
                attach.wait_for()
                assert wizard.locator("li").count() == 4 and attach.is_disabled()
                wizard.get_by_label("预期保存值").fill("same")
                wizard.get_by_label("页面明细表").fill("entries:0:1")
                assert attach.is_disabled()
                wizard.get_by_label("接口明细路径").fill("items:ref:amount")
                assert Copy(project, key).matches()
                for theme in ("light", "dark"):
                    page.locator(".os-theme select").select_option(theme, force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                    wizard.locator("ol").scroll_into_view_if_needed()
                    page.screenshot(path=out / f"draft-{theme}.png")
                attach.click()
            elif generated:
                editor = panel.locator(".wf-form-editor")
                editor.wait_for()
                for op, n in (("create", 2), ("create", 9), ("update", 3), ("delete", None)):
                    editor.get_by_label("操作类型").select_option(op)
                    if n:
                        editor.get_by_label("样本数值").fill(str(n))
                    editor.get_by_text("添加操作", exact=False).first.click()
                assert editor.locator("li").count() == 4
                for theme in ("light", "dark"):
                    page.locator(".os-theme select").select_option(theme, force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                    page.screenshot(path=out / f"draft-{theme}.png")
                editor.get_by_text("生成并绑定计划", exact=True).click()
            else:
                panel.get_by_label("本机计划引用").fill(ref)
                panel.get_by_text("核对并绑定计划", exact=True).click()
            panel.get_by_text("计划已固定", exact=False).wait_for()
            page.get_by_text("保存新版本", exact=True).click()
            page.get_by_text("预览并执行", exact=True).first.click()
            preview = page.locator(".wf-review")
            preview.get_by_text("POST /save/remove", exact=False).first.wait_for()
            assert "k6" not in preview.inner_text()
            start = preview.get_by_text("运行工作流", exact=True)
            assert start.is_disabled()
            preview.locator("input[type=checkbox]").check()
            page.screenshot(path=out / "sequence-approval.png")
            start.click()
            report = page.locator(".wf-result[data-state=done]").filter(has_text="SQLite").first
            report.wait_for(timeout=100000)
            assert "删除 · PASS" in report.inner_text()
            if guided:
                assert report.inner_text().count("UI PASS · API PASS · SQLite PASS") == 4
            report.locator(".wf-local-read summary").click()
            report.get_by_text("重新核对证据").click()
            report.get_by_text("原始证据已核对", exact=False).wait_for()
            invocation = report.locator(".wf-local-read code").first.inner_text()
            tag = invocation.split("--measurement ")[1]
            assert tag.startswith("form:")
            page.screenshot(path=out / "sequence-report.png")
        _, rid, sha = tag.split(":")
        result = read_result(project, rid, sha)
        totals = [6, 14, 6, 5] if guided else [7, 16, 17, 14] if generated else [12, 9, 5]
        assert [s["after"]["api"] for s in result["evidence"]["steps"]] == totals
        assert Copy(project, key).matches()
        server = create_server(project=project, local_only=True, measurement=tag)
        _, reply = asyncio.run(server.call_tool("get_form_result", {}))
        assert isinstance(reply, dict)
        assert reply["gate"] == "PASS" and reply["release"] == "UNDECIDED"
        (out / "sequence.json").write_text(json.dumps(dict(tag=tag, result=reply), indent=2))
        print("Windows form evidence", reply["steps"], reply["recovery"], flush=True)


def verification(url: str) -> None:
    import asyncio
    import sqlite3
    from contextlib import closing
    from unittest.mock import patch

    from testos_cli.local_retest import issue
    from testos_cli.mcp_server import create_server

    project = out / "records-demo"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    (project / "test_empty.py").write_text("def test_empty():\n    assert True\n")
    with closing(sqlite3.connect(project / "data.db")) as db:
        db.executescript("CREATE TABLE entries(x INTEGER); INSERT INTO entries VALUES(1),(2);")

    Fixture.incomplete = True
    with launch("joint", "fresh", project) as page:
        page.locator(".os-recent-task").filter(has_text=project.name).first.click()
        page.locator(".pc-drawer > header button").last.click()
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="联合验证").click()
        zone = page.locator(".wf-local")
        zone.get_by_label("服务地址").fill(url.rstrip("/"))
        zone.get_by_label("入口路径").fill("/start")
        zone.get_by_text("扫描工程并预览").click()
        discover = zone.get_by_text("确认访问并发现控件")
        discover.wait_for()
        assert not Fixture.hits
        discover.click()
        zone.get_by_text("可逆操作 1", exact=False).wait_for()
        for name, value in (
            ("GET 路径", "/records"),
            ("数组字段", "data"),
            ("工程根目录的 SQLite 文件", "data.db"),
            ("表名", "entries"),
            ("预期行数", "2"),
            ("负载路径", "/orders"),
            ("响应关键字", "ready"),
            ("P95 上限", "3000"),
        ):
            zone.get_by_label(name).fill(value)
        zone.get_by_text("保存到节点").click()
        zone.get_by_text("计划已固定", exact=False).wait_for()
        page.get_by_text("保存新版本", exact=True).click()
        page.get_by_text("预览并执行", exact=True).first.click()
        page.locator(".wf-review input[type=checkbox]").check()
        assert Fixture.hits == ["/start"]
        page.get_by_text("运行工作流", exact=True).click()
        result = page.locator(".wf-result[data-state=review]").filter(has_text="SQLite").first
        result.wait_for(timeout=60000)
        assert "BLOCK" in result.inner_text() and "/orders" not in Fixture.hits
        result.locator(".wf-local-read summary").click()
        result.get_by_text("重新核对证据").click()
        result.get_by_text("原始证据已核对", exact=False).wait_for()
        assert "approve-retest" in result.inner_text()
        page.screenshot(path=out / "joint-block.png")
        rid, sha = page.evaluate("""() => {
          const rows=Object.keys(localStorage).filter(k=>k.endsWith('.proofs'))
            .flatMap(k=>JSON.parse(localStorage[k]));
          const proof=rows.flatMap(r=>Object.values(r.items)).find(p=>p.professional);
          return [proof.id,proof.hash];
        }""")

    # Reuse the exact installed browser and project evidence. Never run a paid model.
    with patch.dict(
        os.environ,
        dict(
            TESTOS_PROJECT_HOME=str(out / "joint" / "projects"),
            PLAYWRIGHT_BROWSERS_PATH=str(here / "modules" / "browsers"),
        ),
    ):
        binding: dict[str, Any] = dict(project=project, verification=rid, verification_sha=sha)
        before = create_server(**binding, local_only=True)

        async def use(server: Any, name: str) -> dict[str, Any]:
            _, row = await server.call_tool(name, {})
            return cast(dict[str, Any], row)

        original = asyncio.run(use(before, "get_local_verification"))
        assert original["gate"] == "BLOCK" and original["consistency"] == ["BLOCK"], original
        approval = issue(project, rid, sha, "")
        grant = issue(project, rid, sha, approval["approval_digest"])["grant"]
        server = create_server(**binding, retest_grant=grant)
        Fixture.incomplete = False
        asyncio.run(use(server, "retest_local_verification"))
        state = asyncio.run(use(server, "get_local_verification"))
        assert state["gate"] == "BLOCK" and state["retest"]["gate"] == "PASS", state
        assert state["retest"]["state"] == "COMPLETED" and "/orders" in Fixture.hits
        old = list(Fixture.hits)
        asyncio.run(use(server, "retest_local_verification"))
        assert Fixture.hits == old
        (out / "joint.json").write_text(json.dumps(state, indent=2))
        print("Packaged EXE to read-only MCP to one approved repeat, original retained OK")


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
    elif case in ("sequence", "generated", "guided"):
        sequence(case != "sequence", case == "guided")
    elif case == "tabs":
        tabs()
    else:
        Fixture.hits.clear()
        with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                cases = dict(
                    map=state_map, site=site, performance=performance, verification=verification
                )
                cases[case](f"http://127.0.0.1:{server.server_port}/")
            finally:
                server.shutdown()
