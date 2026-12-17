import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

folder = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:

    def send(req: dict[str, Any]) -> Any:
        if req["op"] == "pick":
            return str(folder / "project-example")
        req["smoke"] = False
        done = subprocess.run(
            [folder / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "bridge.py"],
            cwd=folder,
            env={**os.environ, "LOCALAPPDATA": temp, "TESTOS_PROJECT_HOME": temp},
            input=json.dumps(req).encode(),
            capture_output=True,
            check=True,
        )
        payload = json.loads(done.stdout)
        assert "data" in payload, payload
        return payload["data"]

    first = send(dict(op="inspect", root=str(folder / "example")))["comparison"]
    assert first["gate"] == "BLOCK"
    assert send(dict(op="compare", **first["replay"]))["gate"] == "BLOCK"
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page(viewport={"width": 1220, "height": 800})
    page.set_default_timeout(5000)
    page.on("pageerror", lambda e: print(str(e)[:150]))
    page.expose_function("send", send)
    page.add_init_script("window.__TAURI__={core:{invoke:(_,args)=>window.send(args.request)}}")
    page.goto((Path("apps/desktop/dist/index.html").resolve()).as_uri())

    def click(name: str) -> None:
        page.get_by_text(name, exact=True).first.click()

    page.locator(".os-app-tiles a").first.wait_for(timeout=30000)
    if "--evidence-only" in sys.argv:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        seen: list[str] = []

        class Site(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:
                seen.append(self.path)
                content = (
                    '<h1>Home</h1><a href="/orders">Orders</a>'
                    '<details data-testid="filters"><summary>Filter</summary><p>Open</p></details>'
                    if self.path == "/"
                    else "<h1>Orders</h1>"
                )
                data = (
                    "<!doctype html><html lang=en><title>Fixture</title><main>"
                    + content
                    + "</main></html>"
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        def execute_assertion(expected: str) -> None:
            click("预览并执行")
            review = page.locator(".wf-review")
            assert not review.locator("input").is_checked(), review.inner_text()
            assert "UI 验收断言" in review.inner_text()
            assert "提交后台" not in review.inner_text()
            review.locator("input").check()
            click("运行工作流")
            record = page.locator(".wf-result").filter(has_text="UI 验收断言")
            page.locator(".test-start fieldset:not([disabled])").first.wait_for(timeout=45000)
            assert expected in record.inner_text(), record.inner_text()
            assert expected in page.locator(".flow-verdict").inner_text()
            assert page.locator(".wf-result").count() == 3
            print(record.inner_text()[:140])

        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        click("自定义工作流")
        with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                page.locator(".flow-inspector input[type=url]").fill(
                    f"http://127.0.0.1:{server.server_port}/"
                )
                page.once("dialog", lambda d: d.accept())
                click("发现页面与控件")
                choices = page.locator(".flow-candidates")
                choices.get_by_text("/orders", exact=True).wait_for(timeout=30000)
                assert "/orders" not in seen
                assert choices.locator("input:checked").count() == 0
                choices.get_by_text("/orders", exact=True).click()
                choices.get_by_text("filters", exact=False).click()
                assert choices.locator("input:checked").count() == 2
                click("添加验收断言")
                minimum = page.locator(".flow-inspector input[type=number]")
                assert page.locator('.wf-board path[data-port="ui.v1"]').count() == 1
                minimum.fill("1")
                execute_assertion("PASS")
                assert "/orders" in seen
                assert "截图索引 · 2" in page.locator(".wf-result").first.inner_text()
                page.screenshot(path="work/flow-evidence.png")
                minimum.fill("2")
                execute_assertion("FAIL")
            finally:
                server.shutdown()
        page.locator(".flow-log header button").click()
        page.locator(".wf-node").first.locator(".wf-body").click()
        page.locator(".flow-inspector input[type=url]").fill("http://127.0.0.1:1/")
        assert not page.locator(".flow-candidates input:checked").count()
        execute_assertion("INCONCLUSIVE")
        print("Discovery, approved interaction, assertion pass/fail and missing data OK")
        sys.exit(0)

    if "--planning-only" in sys.argv:

        def draft_goal(text: str) -> None:
            page.locator(".agent-toggle").click()
            page.locator(".agent-panel textarea").fill(text)
            page.locator(".agent-plan").click()
            page.get_by_text("采用草案", exact=True).wait_for()
            assert not page.locator(".wf-result,.wf-review").count()

        draft_goal("检查网站布局，再跑代码测试")
        click("采用草案")
        assert page.locator(".wf-node").count() == 3
        page.locator(".agent-toggle").click()
        click("检查当前工作流")
        review = page.locator(".wf-review")
        assert review.locator(".flow-audit button").count() == 2
        assert not review.locator("input").count()
        review.locator(".flow-audit button").first.click()
        page.locator(".flow-inspector input[type=url]").wait_for()
        page.locator(".wf-layout").get_by_text("离线故障样例", exact=True).click()
        draft_goal("性能测试")
        assert page.locator(".wf-node").count() == 3
        page.locator(".flow-ai header button").click()
        page.locator(".wf-node").nth(1).locator(".wf-body").click()
        click("调试此节点")
        assert "样例只能单独运行" in review.inner_text()
        assert not review.locator("input").count()
        review.locator("header button").click()
        page.locator(".wf-node").first.locator(".wf-body").click()
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel").get_by_text("预览节点调试", exact=False).click()
        assert review.locator("input").count() == 1
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        assert "代码测试" not in review.inner_text()
        assert "提交后台" not in review.inner_text()
        review.locator("input").check()
        click("运行工作流")
        page.locator(".wf-result").filter(has_text="REVIEW").wait_for(timeout=45000)
        assert page.locator(".wf-result").count() == 2
        assert page.locator(".flow-summary progress").evaluate("e=>e.value===2 && e.max===2")
        assert "局部结果" in page.locator(".flow-summary").inner_text()
        page.screenshot(path="work/agent-debug.png")
        click("预览并执行")
        assert review.locator(".flow-audit button").count() > 0
        assert not review.locator("input").count()
        print("Agent drafting, preflight, dependency scope and isolated debug OK")
        sys.exit(0)

    if "--assistant-only" in sys.argv:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        received: list[dict[str, Any]] = []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                reply = json.dumps(
                    {"answer": "Fixture response", "sources": ["F1"], "next": "Review"}
                )
                if received[-1]["messages"][-1]["content"] == "检查网站布局":
                    reply = json.dumps(
                        dict(
                            steps=["ui"],
                            reason="Planner fixture",
                            gaps=[],
                            nodes=[dict(after=[], mobile=True)],
                        )
                    )
                body = json.dumps(
                    {"choices": [{"message": {"content": reply}, "finish_reason": "stop"}]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                send(
                    dict(
                        op="models",
                        action="save",
                        url=f"http://127.0.0.1:{server.server_port}/v1",
                        model="fixture",
                    )
                )
                page.locator(".os-rail").get_by_text("项目", exact=True).click()
                click("打开项目")
                page.locator(".suite-plan").wait_for(timeout=20000)
                page.locator(".agent-toggle").click()
                assistant = page.locator(".agent-panel")
                assistant.locator(".agent-local").click()
                assistant.locator(".agent-data").get_by_text("pytest", exact=False).first.wait_for()
                assistant.locator("textarea").fill("Explain this plan")
                click("预览问题")
                assistant.locator(".agent-preview").wait_for(timeout=15000)
                assert not received
                click("确认发送")
                assistant.get_by_text("Fixture response").wait_for(timeout=15000)
                assert len(received) == 1
                assert "project-example" not in str(received)
                assert "pytest" in str(received)
                page.screenshot(path="work/assistant-local.png", animations="disabled")
                page.locator(".agent-toggle").click()
                page.locator(".agent-toggle").click()
                assert assistant.get_by_text("Fixture response").is_visible()
                page.locator(".os-rail").get_by_text("首页", exact=True).click()
                assistant.get_by_text("Fixture response").wait_for(state="detached")
                assert not page.evaluate(
                    "JSON.stringify(localStorage).includes('Fixture response')"
                )
                assistant.locator("textarea").fill("检查网站布局")
                assert len(received) == 1
                page.once("dialog", lambda dialog: dialog.accept())
                assistant.locator(".agent-model").click()
                page.get_by_text("Planner fixture", exact=True).wait_for(timeout=18000)
                assert len(received) == 2 and "project-example" not in str(received)
                assert not page.locator(".wf-node").count()
                click("采用草案")
                assert page.locator(".wf-node").count() == 2
                assert page.get_by_label("追加窄屏", exact=True).is_checked()
                assert not page.locator(".wf-result,.wf-review").count()
                print("Assistant preview, citations, isolation and approved workflow generation OK")
            finally:
                server.shutdown()
        sys.exit(0)

    if "--canvas-only" in sys.argv:
        rail = page.locator(".os-rail")
        rail.get_by_text("新建测试", exact=True).click()
        click("自定义工作流")
        surface = page.locator(".wf-scroll")
        props = page.locator(".flow-inspector")
        screen = page.locator(".wf-layout")
        surface.wait_for()
        page.locator(".wf-layout input[type=url]").fill("http://127.0.0.1:1/")
        bounds = surface.bounding_box()
        assert bounds and bounds["height"] > 0.70 * 800

        def move_between(x1: float, y1: float, x2: float, y2: float) -> None:
            page.mouse.move(x1, y1)
            page.mouse.down()
            page.mouse.move(x2, y2, steps=8)
            page.mouse.up()

        nodes = screen.locator(".wf-node")
        a, b = [item.bounding_box() for item in nodes.all()]
        assert a and b
        for offset, dx, dy in [(92, 54, 0), (22, 0, -155), (90, -95, -145)]:
            move_between(a["x"] + 80, a["y"] + offset, a["x"] + 80 + dx, a["y"] + offset + dy)
            result = nodes.first.bounding_box()
            assert (
                result and abs(result["x"] - a["x"] - dx) < 2 and abs(result["y"] - a["y"] - dy) < 2
            ), (a, result, dx, dy)
            assert nodes.nth(1).bounding_box() == b
            click("撤销")
        page.keyboard.down("Shift")
        move_between(a["x"] - 18, a["y"] - 15, b["x"] + 212, b["y"] + 140)
        page.keyboard.up("Shift")
        assert screen.locator('.wf-node[data-active="true"]').count() == 2
        move_between(a["x"] + 50, a["y"] + 24, a["x"] + 95, a["y"] - 96)
        for i, old in enumerate((a, b)):
            now = nodes.nth(i).bounding_box()
            assert now and abs(now["x"] - old["x"] - 45) < 2, (old, now)
            assert abs(now["y"] - old["y"] + 120) < 2
        click("撤销")
        ox, oy = bounds["x"] + 42, bounds["y"] + 130
        move_between(ox, oy, ox + 35, oy + 20)
        now = nodes.first.bounding_box()
        assert now and abs(now["x"] - a["x"] - 35) < 2
        page.mouse.wheel(0, -130)
        page.wait_for_function(
            "document.querySelector('.flow-zoom').innerText.indexOf('100%')===-1"
        )
        z = nodes.first.bounding_box()
        assert z
        move_between(z["x"] + 80, z["y"] + 92, z["x"] + 40, z["y"] - 23)
        after = nodes.first.bounding_box()
        assert after and abs(after["x"] - z["x"] + 40) < 2 and abs(after["y"] - z["y"] + 115) < 2
        click("撤销")
        page.get_by_label("适应画布", exact=True).click()
        click("自动排列")
        source = page.get_by_label("output 1", exact=True).bounding_box()
        dest = page.get_by_label("input 2", exact=True).bounding_box()
        assert source and dest
        sx, sy = source["x"] + 9, source["y"] + 9
        move_between(sx, sy, dest["x"] + 9, dest["y"] + 9)
        assert screen.locator(".wf-board > svg > path").count() == 0
        click("撤销")
        move_between(sx, sy, ox, oy)
        page.locator(".flow-library").get_by_text("UI 自动巡检", exact=True).click()
        assert nodes.count() == 3 and screen.locator(".wf-board > svg > path").count() == 3
        click("撤销")
        page.mouse.dblclick(ox, oy)
        page.get_by_placeholder("搜索节点或驱动").fill("Playwright")
        page.get_by_placeholder("搜索节点或驱动").press("Enter")
        assert nodes.count() == 3 and screen.locator(".wf-board > svg > path").count() == 2
        click("撤销")
        click("步骤")
        assert page.locator(".flow-list .wf-row").count() == 2
        click("画布")
        divider = props.get_by_role("separator").bounding_box()
        assert divider
        move_between(divider["x"] + 2, divider["y"] + 80, divider["x"] - 55, divider["y"] + 80)
        assert props.evaluate("el=>el.clientWidth>340")
        page.get_by_label("收起属性").click()
        assert not props.count()
        page.get_by_label("节点属性", exact=True).click()
        click("用 AI 调整步骤")
        page.locator(".flow-ai textarea").fill("检查网页布局")
        click("本机匹配模板")
        page.locator(".flow-ai").get_by_text("采用草案", exact=True).wait_for()
        assert not page.locator(".wf-result").count()
        page.locator(".flow-ai header button").click()
        pos = nodes.first.bounding_box()
        assert pos
        move_between(pos["x"] + 80, pos["y"] + 90, pos["x"] + 15, pos["y"] - 68)
        assert nodes.first.evaluate("n=>parseFloat(n.style.top)<0")
        click("保存新版本")
        page.locator(".notice button").click()
        click("节点库")
        click("插入已保存工作流")
        page.locator(".flow-library details button").first.click()
        assert nodes.count() == 3 and screen.locator(".wf-board > svg > path").count() == 2
        assert nodes.evaluate_all("els=>new Set(els.map(e=>e.dataset.id)).size") == 3
        click("预览并执行")
        assert not page.locator(".wf-review input").is_checked()
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        page.locator(".wf-review header button").click()
        assert not page.locator(".wf-result").count()
        print("Canvas interactions and reuse OK")
        sys.exit(0)

    if "--layout-only" in sys.argv:
        rail = page.locator(".os-rail")

        def capture_layout(area: str) -> None:
            for width, height in [(960, 540), (1024, 650), (1280, 720), (1440, 900)]:
                page.set_viewport_size(dict(width=width, height=height))
                for theme in ("dark", "light"):
                    page.locator(".os-theme select").select_option(theme, force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert rail.evaluate(
                        "e=>e.scrollHeight<=e.clientHeight+1 && e.scrollWidth<=e.clientWidth+1"
                    ), (area, width, theme)
                    assert page.locator(".os-main").evaluate("e=>e.scrollWidth<=e.clientWidth+1"), (
                        area,
                        width,
                        theme,
                    )
                    if area == "project":
                        plan = page.locator(".suite-plan")
                        plan.evaluate("e=>e.scrollIntoView({block:'start'})")
                        assert plan.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                    if area == "review":
                        assert page.locator(".scope-body").evaluate(
                            "e=>parseFloat(getComputedStyle(e).paddingLeft)>=16 && "
                            "e.scrollWidth<=e.clientWidth+1"
                        )
                        assert page.locator(".modal-footer").evaluate(
                            "e=>e.getBoundingClientRect().bottom<=innerHeight"
                        )
                    if area == "editor":
                        assert page.locator(".wf-scroll").evaluate(
                            "e=>e.scrollHeight<=e.clientHeight+1"
                        )
                        assert page.locator("aside .wf-cases").first.is_visible()
                    if area in ("editor", "scope"):
                        target = page.locator(".wf-layout" if area == "editor" else ".wf-review")
                        target.evaluate("e=>e.scrollIntoView({block:'center'})")
                        assert target.evaluate(
                            "e=>e.getBoundingClientRect().top < innerHeight - 100"
                        )
                    page.screenshot(
                        path=f"work/layout-{area}-{width}-{theme}.png", animations="disabled"
                    )

        capture_layout("home")
        rail.get_by_text("项目", exact=True).click()
        click("打开项目")
        page.locator(".suite-plan").wait_for(timeout=20000)
        capture_layout("project")
        click("审查并运行")
        page.locator(".scope-body").wait_for()
        capture_layout("review")
        page.keyboard.press("Escape")
        rail.get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="代码测试").click()
        capture_layout("editor")
        click("预览并执行")
        page.locator(".wf-review:focus").wait_for()
        capture_layout("scope")
        print("40 desktop layout checks passed")
        sys.exit(0)

    def inspect_ui() -> None:
        page.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
        click("启动浏览器自检")
        page.locator(".wf").get_by_text("自检通过", exact=False).wait_for(timeout=25000)
        page.locator(".wf-tile").filter(has_text="性能测试").click()
        click("查看本机引擎包")
        if not os.getenv("TESTOS_K6_CATALOG"):
            page.get_by_text("TESTOS_K6_CATALOG", exact=False).wait_for()
        page.locator(".os-rail").get_by_text("项目", exact=True).click()
        click("打开项目")
        page.get_by_text("回归计划", exact=False).first.wait_for(timeout=20000)
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="代码测试").click()
        click("节点库")
        page.locator(".flow-library").get_by_text("UI 自动巡检", exact=True).click()
        page.locator(".wf-layout input[type=url]").fill("http://127.0.0.1:1/")
        page.get_by_label("output 1", exact=True).click()
        page.get_by_label("input 3", exact=True).click()
        click("预览并执行")
        page.locator(".wf-box input[type=checkbox]").last.check()
        if "--mixed-only" in sys.argv:
            click("提交本机后台测试（仅当前项目）")
            receipt = page.get_by_label("任务凭证", exact=True)
            receipt.wait_for(timeout=30000)
            assert receipt.input_value().startswith("local-")
            for _ in range(25):
                click("查询后台任务")
                page.locator(".test-start fieldset:not([disabled])").first.wait_for(timeout=20000)
                if page.get_by_text("SKIPPED", exact=False).count():
                    break
                page.wait_for_timeout(500)
            page.get_by_text("SKIPPED", exact=False).first.wait_for()
            click("查看检查结果")
            page.locator(".wf-result").filter(has_text="BLOCK").first.wait_for(timeout=15000)
            click("查看检查明细")
            report = json.loads(page.locator("details pre").inner_text())
            assert report["gate"] == "BLOCK" and len(report["cases"]) == 2
            assert all(len(c["runs"]) == 2 for c in report["cases"])
            print("Mixed desktop approval, blocked downstream and case evidence OK")
            return
        click("运行工作流")
        page.locator(".wf-result").filter(has_text="BLOCK").wait_for(timeout=60000)
        assert "未执行" in page.locator(".wf-result").nth(1).inner_text()
        page.locator(".wf").screenshot(path="work/workflow-block.png")
        click("返回测试方式")
        click("自定义工作流")
        page.locator(".wf-layout input[type=url]").fill("http://127.0.0.1:1/")
        click("节点库")
        page.locator(".flow-library").get_by_text("代码测试", exact=True).click()
        click("预览并执行")
        page.locator(".wf-box input[type=checkbox]").last.check()
        click("运行工作流")
        click("停止后续步骤")
        page.get_by_text("返回测试方式", exact=True).click(timeout=30000)
        page.locator(".test-start details:has(.wf-result)").first.locator(
            ":scope > summary"
        ).click()
        click("恢复未执行步骤")
        assert page.locator(".wf-node[data-kind=suite]").count() == 1
        assert not page.locator(".wf-node[data-kind=ui]").count()
        assert not page.locator(".wf-result").count()
        click("返回测试方式")
        click("自定义工作流")
        page.locator(".wf-layout").get_by_text("离线故障样例", exact=True).click()
        click("预览并执行")
        page.locator(".wf-box input[type=checkbox]").last.check()
        click("运行工作流")
        page.locator(".wf-result").filter(has_text="REVIEW").wait_for(timeout=45000)
        assert page.locator(".wf-result").count() == 2
        click("返回测试方式")
        page.locator(".wf-tile").filter(has_text="UI 自动巡检").click()
        click("运行离线故障样例")
        page.locator(".uit-report").wait_for(timeout=45000)
        assert "REVIEW" in page.locator(".uit-report").inner_text()
        flow = page.locator(".uit-report .tour-plan")
        flow.locator("li button").nth(2).click()
        assert "交互失败" in flow.locator(".tour-detail").inner_text()
        assert page.get_by_text("未验证控件与原因", exact=True).count()
        assert "查看失败证据" in flow.locator(".tour-jump").first.inner_text()
        flow.locator(".tour-jump").first.click()
        assert "/orders" in page.locator(".uit-report summary:focus").inner_text()
        assert page.locator(".uit-report summary:focus").count() == 1
        flow.screenshot(path="work/ui-flow-result.png")
        page.get_by_text("查看巡检截图", exact=True).first.click()
        page.locator(".uit-report img").wait_for(timeout=15000)
        page.locator(".ui-studio").screenshot(path="work/ui45-installed.png")
        run_id = page.locator("[data-run]").get_attribute("data-run")
        assert run_id
        page.reload()
        page.locator(".os-app-tiles a").first.wait_for(timeout=30000)
        for title in ("执行中心", "测试报告"):
            page.locator(".os-rail").get_by_text(title, exact=True).click()
            page.locator(".tour-archive summary").first.click(timeout=30000)
            click("读取巡检记录")
            page.locator(".tour-record").filter(has_text=run_id[:8]).click(timeout=30000)
            page.locator(f'[data-run="{run_id}"]').wait_for(timeout=30000)
            click("查看原始计划")
            assert "/orders" in page.locator(".tour-origin pre").inner_text()
            page.get_by_text("查看巡检截图", exact=True).first.click()
            page.locator(".uit-report img").wait_for(timeout=15000)
        page.screenshot(path="work/ui-history.png")

    if "--background-only" in sys.argv or "--resources-only" in sys.argv:
        resources = "--resources-only" in sys.argv
        import time
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        class LocalPage(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:
                style = self.path == "/a.css"
                data = (
                    b"h1{color:navy}"
                    if style
                    else (
                        b'<!doctype html><html lang="en"><head><title>Test</title>'
                        b'<link rel="stylesheet" href="/a.css"></head>'
                        b'<body><h1>Local</h1></body></html>'
                    )
                )
                if not resources:
                    data = (
                        b'<!doctype html><html lang="en"><title>Test</title><h1>Local</h1></html>'
                    )
                self.send_response(200)
                self.send_header("Content-Type", "text/css" if style else "text/html")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        os.environ["TESTOS_FLOW_HOME"] = str(Path(temp) / "shared")
        page.set_default_timeout(20000)
        with ThreadingHTTPServer(("127.0.0.1", 0), LocalPage) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                page.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
                page.locator(".wf-tile").filter(has_text="代码测试").click()
                click("查看本机引擎包")
                if not os.getenv("TESTOS_NODE_CATALOG"):
                    page.get_by_text("可从桌面包离线安装", exact=False).wait_for()
                    page.once("dialog", lambda dialog: dialog.accept())
                    click("安装并启用")
                    page.get_by_text("已启用托管版本", exact=False).wait_for()
                page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
                click("自定义工作流")
                page.locator(".wf-layout input[type=url]").fill(
                    f"http://127.0.0.1:{server.server_port}/"
                )
                if resources:
                    page.on("dialog", lambda dialog: dialog.accept())
                    click("自动发现页面资源")
                    page.wait_for_function(
                        """() => Array.from(document.querySelectorAll('.wf-layout textarea'))
                          .some(el => el.value === '/a.css')""",
                        timeout=40000,
                    )
                click("预览并执行")
                submit = page.get_by_text("提交后台巡检（可关闭界面）", exact=True)
                assert submit.is_disabled()
                page.locator(".wf-box input[type=checkbox]").last.check()
                submit.click()
                field = page.get_by_label("任务凭证", exact=True)
                field.wait_for()
                key = field.input_value()
                assert len(key) == 32
                page.reload()
                page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
                click("后台巡检与接管")
                assert field.input_value() == key
                for _ in range(20):
                    click("查询后台任务")
                    page.locator(".test-start fieldset:not([disabled])").first.wait_for()
                    if (
                        page.get_by_text("FINISHED", exact=False).count()
                        or page.get_by_text("REVIEW", exact=False).count()
                    ):
                        break
                    time.sleep(0.5)
                click("查看检查结果")
                page.get_by_text("本次只检查页面和布局", exact=False).wait_for()
                click("查看检查明细")
                report = json.loads(page.locator("details pre").inner_text())
                assert report["status"] == "OBSERVED", report
                print("Background UI submission, reload and evidence OK")
            finally:
                server.shutdown()
        browser.close()
        sys.exit(0)

    if "--inspection-only" in sys.argv or "--mixed-only" in sys.argv:
        inspect_ui()
        browser.close()
        print("Desktop inspection and screenshot OK")
        sys.exit(0)

    page.screenshot(path="work/desk.png")
    # Exercise first use before configuring any model or workspace.
    click("试跑内置样例")
    page.get_by_role("dialog").get_by_text("确认执行", exact=True).click()
    page.locator(".ws-failure-banner").wait_for(timeout=60000)
    click("运行报告")
    summary = page.locator(".ws-report-fields dd").first
    plan_id = page.locator(".ws-report-fields dd").nth(1).inner_text()
    assert plan_id and plan_id != "—"
    report_id = summary.inner_text()
    assert page.locator(".ws-verdict").inner_text().strip() == "BLOCK"
    assert "test_retry.py" in page.locator(".ws-content").inner_text()
    page.reload()
    page.locator(".os-app-tiles a").first.wait_for(timeout=30000)
    page.locator(".os-rail").get_by_text("测试报告", exact=True).click()
    page.locator(".shared-records .drow").first.click()
    click("运行报告")
    assert summary.inner_text() == report_id
    assert page.locator(".ws-report-fields dd").nth(1).inner_text() == plan_id
    assert page.locator(".ws-verdict").inner_text().strip() == "BLOCK"
    assert "test_retry.py" in page.locator(".ws-content").inner_text()
    print("First use and history replay OK", flush=True)
    click("首页")
    click("配置模型")
    click("Ollama")
    assert page.locator("#model-url").input_value() == "http://127.0.0.1:11434/v1"
    page.locator("#model-name").fill("fixture-local")
    page.locator("#connection-name").fill("Local A")
    click("保存配置")
    page.get_by_text("已保存，可以测试连接。").wait_for()
    page.locator(".model-item").filter(has_text="Local A").wait_for()
    assert not page.locator("#max-output-tokens").count()
    page.screenshot(animations="disabled", path="work/models-desktop.png")
    page.locator(".os-theme select").select_option("dark")
    page.set_viewport_size({"width": 960, "height": 730})
    page.screenshot(animations="disabled", path="work/models-desktop-dark.png")
    assert page.locator(".model-console").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    page.locator(".os-theme select").select_option("light")
    page.set_viewport_size({"width": 1220, "height": 800})
    click("添加连接")
    click("DeepSeek")
    page.locator("#model-name").fill("fixture-secondary")
    click("保存配置")
    page.locator(".model-item").filter(has_text="fixture-secondary").wait_for()
    click("设为默认")
    page.get_by_text("已设为默认连接。").wait_for()
    click("删除连接")
    click("取消")
    click("删除连接")
    click("确认删除")
    page.locator(".model-item").filter(has_text="fixture-secondary").wait_for(state="hidden")
    click("Local A")
    click("删除连接")
    click("确认删除")
    page.locator(".model-item").wait_for(state="hidden")
    click("首页")
    click("试跑内置样例")
    page.get_by_role("dialog").get_by_text("确认执行", exact=True).wait_for()
    page.keyboard.press("Escape")
    click("首页")
    click("同步")
    click("新建草稿")
    page.get_by_label("title", exact=True).fill("Trial")
    page.get_by_label("description", exact=True).fill("Test")
    page.get_by_label("criteria.0.description", exact=True).fill("Order")
    click("保存本地草稿")
    page.locator(".hub summary").first.wait_for()
    page.locator(".hub .ws-tabs button").nth(1).click()
    page.locator(".hub input").first.fill("Test orders")
    page.locator(".hub textarea").fill("Verify retry")
    click("保存离线任务")
    page.locator(".hub summary").first.wait_for()
    page.reload()
    page.locator(".os-app-tiles a").first.wait_for()
    click("同步")
    assert "Trial" in page.locator(".hub summary").first.inner_text()
    page.locator(".os-brand").click()
    click("团队登录")
    assert (
        page.get_by_role("dialog").locator("input").input_value() == "https://testos.zephastra.com"
    )
    click("继续本地使用")
    page.keyboard.press("Control+k")
    page.locator(".os-launch-grid").wait_for()
    page.keyboard.press("Escape")
    click("一键测试项目")
    page.get_by_role("dialog").get_by_text("确认执行", exact=True).wait_for()
    page.keyboard.press("Escape")
    click("首页")
    click("订单重试回归")
    page.locator(".os-rail").get_by_text("测试资产", exact=True).click()
    page.get_by_text("管理团队需求、用例与数据").wait_for()
    page.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
    page.get_by_text("管理团队驱动").wait_for()
    inspect_ui()
    click("首页")
    click("订单重试回归")
    page.locator(".os-rail").get_by_text("项目", exact=True).click()
    click("审查并运行")
    click("确认执行")
    page.get_by_text("等待修复并复测", exact=False).wait_for(timeout=30000)
    page.get_by_text("AI 诊断", exact=False).first.wait_for()
    page.screenshot(path="work/evidence.png")
    click("测试计划")
    page.get_by_text("test_retry.py", exact=True).wait_for()
    click("运行报告")
    report_body = page.locator(".ws-content")
    report_body.locator(".ws-case-report").get_by_text("test_retry.py", exact=True).wait_for()
    report_body.locator(".ws-measures dd").first.wait_for()
    raw = report_body.get_by_text("完整报告", exact=True).locator("..")
    assert not raw.locator("pre").is_visible()
    raw.locator("summary").click()
    raw.locator("pre").wait_for()
    assert "test_retry.py" in raw.locator("pre").inner_text()
    click("检查与证据")
    click("首页")
    click("边界漏测分析")
    click("静态变异")
    page.get_by_text("完整报告").wait_for()
    click("首页")
    page.locator(".os-intent-composer textarea").fill("threshold 10")
    click("创建测试任务")
    assert page.locator("textarea").input_value() == "threshold 10"
    page.locator(".os-rail").get_by_text("测试任务", exact=True).click()
    page.locator("textarea").wait_for()
    click("首页")
    click("状态模型实验室")
    click("运行基准")
    page.get_by_text("正常对照误拦截次数").wait_for()
    click("首页")
    click("状态模型实验室")
    click("验证候选")
    page.get_by_text("完整报告").wait_for()
    page.locator(".os-rail").get_by_text("测试报告", exact=True).click()
    page.locator(".drow").first.click()
    page.get_by_text("完整报告").wait_for()
    page.locator(".os-language select").select_option("en-US")
    page.locator(".os-brand").click()
    page.get_by_text("Open project").first.wait_for()
    page.locator(".os-theme select").select_option("dark")
    page.set_viewport_size({"width": 930, "height": 650})
    assert page.evaluate(
        "document.querySelector('.os-main').scrollWidth<=document.querySelector('.os-main').clientWidth"
    )
    page.screenshot(path="work/desk-dark.png")
    browser.close()
    print("Desktop UI OK")
