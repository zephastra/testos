"""Run the shared production pages with local, deterministic HTTP responses."""

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import Route, sync_playwright

build = Path("apps/web/.next").resolve()
rows: dict[str, dict[str, Any]] = {}
admin = True
requested: list[str] = []
workflow_fixture = False


def serve(route: Route) -> None:
    req = route.request
    path = urlsplit(req.url).path
    if req.headers.get("rsc") == "1" and path in ("/drivers", "/new-test"):
        route.fulfill(path=build / f"server/app{path}.rsc", content_type="text/x-component")
        return
    if req.resource_type == "document" and path in (
        "/ai-settings",
        "/console",
        "/drivers",
        "/test-design",
        "/workspaces",
        "/ai-tests",
        "/runs",
        "/regressions",
        "/new-test",
        "/workspace",
    ):
        route.fulfill(path=build / f"server/app{path}.html", content_type="text/html")
        return
    if path.startswith("/_next/static/"):
        asset = (build / path.removeprefix("/_next/")).resolve()
        assert asset.is_relative_to(build / "static")
        route.fulfill(path=asset)
        return
    headers = {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "*",
        "Access-Control-Allow-Methods": "GET, PUT, POST, DELETE, OPTIONS",
    }
    response: Any = []
    if req.method != "OPTIONS":
        requested.append(path)
        stamp = "2026-12-15T00:00:00Z"
        run = dict(
            id="trial",
            scenario_id="Trial",
            environment="fixture",
            execution_status="COMPLETED",
            validity="VALID",
            outcome="FAIL",
            release_decision="BLOCK",
            started_at=stamp,
            finished_at=stamp,
            reasons=["fixture"],
        )
        if path.endswith("/workspaces"):
            response = [dict(id="local", name="Trial", status="ACTIVE")]
        if path.endswith("/projects"):
            response = [dict(id="project", name="Trial", workspace_id="local")]
        if path.endswith("/drivers"):
            response = [
                dict(
                    manifest=dict(id="pytest", name="pytest", engine="Python", kinds=["unit"]),
                    installations=[],
                    availability="DRAFT",
                    settings=dict(enabled=True),
                )
            ]
        if path.endswith("/runs/trial/diagnose"):
            response = dict(
                model="fixture-team",
                evidence={},
                diagnosis=dict(
                    findings=[
                        dict(
                            observation="Fixture observation", hypothesis="Unknown", evidence_ids=[]
                        )
                    ],
                    gaps=["Trace"],
                    next_checks=["Review"],
                ),
            )
        if path.endswith("/runs"):
            response = [run]
        frozen = dict(
            id="perf",
            content=dict(
                title="Local frozen workload", scenario=dict(kind="performance", stages=[])
            ),
        )
        if workflow_fixture and path.endswith("/regressions"):
            response = [frozen]
        if path.endswith("/regressions/perf"):
            response = frozen
        if path.endswith("/regressions/perf/execute"):
            body = req.post_data_json
            assert isinstance(body, dict)
            assert body["confirm_data_effects"] is True
            response = dict(run=run)
        if path.endswith("/regressions/perf/runs/trial/result"):
            first = requested.count(path) == 1
            report_run = {**run, "execution_status": "RUNNING"} if first else run
            response = dict(
                report=dict(run=report_run), comparison=dict(gate="BLOCK", comparable=True)
            )
        if path.endswith("/runs/trial/report"):
            response = dict(
                run=run,
                checks=[dict(index=1, passed=False, name="Trial", details={})],
                artifacts=[],
                details={},
                observations={},
            )
        if path.endswith("/requirements"):
            response = [dict(id="demo", version=1, content=dict(title="Trial"))]
        if path.endswith("/auth/me"):
            response = {"roles": ["admin" if admin else "viewer"]}
        if path.endswith("/ai/assistant"):
            content = req.post_data_json
            assert isinstance(content, dict)
            assert "FAIL" in str(content["payload"]["facts"])
            response = (
                dict(answer="Test response", sources=["F1"], next="Review")
                if content.get("digest")
                else dict(model="fixture", endpoint="https://fixture.invalid", digest="a" * 64)
            )
        if path.endswith("/ai/providers"):
            response = dict(
                connections=list(rows.values()), encryption_ready=True, max_daily_plans=20
            )
        if "/ai/providers/" in path:
            key = path.split("/ai/providers/")[1].split("/")[0]
            if req.method == "PUT":
                body = req.post_data_json
                assert isinstance(body, dict)
                assert body["max_daily_plans"] == 20 and body["max_output_tokens"] == 4000
                rows[key] = dict(
                    id=key,
                    name=body["name"],
                    model=body["model"],
                    base_url=body["base_url"],
                    is_default=True,
                    revision="first",
                    has_key=True,
                )
            if req.method == "DELETE":
                rows.pop(key)
            if path.endswith("/test"):
                response = {"model": rows[key]["model"]}
    route.fulfill(json=response, headers=headers)


def paired_inspection(client: Any) -> None:
    """Run only the offline fixture through a disposable, loopback-only pairing."""
    import secrets
    import tempfile
    from threading import Thread

    from testos_cli.ui_connect import server

    origin = "https://testos.invalid"
    code = secrets.token_urlsafe(24)
    endpoint = "http://127.0.0.1:17878/tour"
    with tempfile.TemporaryDirectory() as temp, server(origin, code, Path(temp)) as service:
        worker = Thread(target=service.serve_forever, daemon=True)
        worker.start()
        try:
            client.context.grant_permissions(["local-network-access"], origin=origin)
            client.route(endpoint, lambda route: route.continue_())
            panel = client.locator(".ui-studio")
            panel.locator("input[type=password]").fill(code)
            panel.get_by_text("运行离线故障样例", exact=True).click()
            panel.locator(".tour-plan li[data-live=true]").first.wait_for(timeout=20000)
            panel.locator(".uit-report").wait_for(timeout=45000)
            ticket = panel.locator("[data-run]").get_attribute("data-run")
            assert ticket
            client.goto(origin + "/runs")
            client.locator(".tour-archive summary").first.click()
            panel.locator("input[type=password]").fill(code)
            panel.get_by_text("读取巡检记录", exact=True).click()
            panel.locator(".tour-record").filter(has_text=ticket[:8]).click()
            panel.locator(".tour-plan button").nth(2).click()
            panel.get_by_text("查看失败证据", exact=False).first.click()
            assert "/orders" in panel.locator("summary:focus").inner_text()
            panel.locator("summary:focus").locator("..").get_by_text("查看巡检截图").click()
            panel.locator(".uit-report img").wait_for()
            assert panel.locator("[data-run]").get_attribute("data-run") == ticket
            print("Paired inspection, live stage and archived evidence OK", flush=True)

            # Keep the earlier real pairing check separate from this deterministic UI fixture.
            from unittest.mock import patch

            from testos_gui.tour import fixtures

            blocked = fixtures(False)
            blocked["/"] += (
                '<script src="http://127.0.0.1:1/PRIVATE_MARKER"></script>'
                '<script src="http://127.0.0.1:1/other"></script>'
            )
            client.goto(origin + "/new-test")
            client.locator(".wf-tile").filter(has_text="UI 自动巡检").click()
            panel.locator("input[type=password]").fill(code)
            with patch("testos_cli.ui_client.fixtures", return_value=blocked):
                panel.get_by_text("运行离线故障样例", exact=True).click()
                report = panel.locator(".uit-report")
                report.wait_for(timeout=45000)
                assert "跨来源请求已拦截 · 脚本 × 2" in report.inner_text()
                assert "INCOMPLETE" in report.inner_text()
                assert "PRIVATE_MARKER" not in report.inner_text()
                report.locator('p[role="note"]').wait_for()
                report.screenshot(path="work/ui-blocked-report.png", animations="disabled")
            print("Blocked resource explanation OK", flush=True)
        finally:
            client.unroute(endpoint)
            service.shutdown()
            worker.join()


with sync_playwright() as pw:
    # Use one rasterization path for rounded button edges in both clients.
    browser = pw.chromium.launch(channel="msedge", args=["--disable-gpu-rasterization"])
    page = browser.new_context(viewport=dict(width=1220, height=800)).new_page()
    page.set_default_timeout(6000)
    page.on("pageerror", lambda e: print("page error", e))
    page.route("**/*", serve)
    page.add_init_script(
        """localStorage.setItem('testos.session',JSON.stringify({
        tenant_id:'default',principal_id:'trial',display_name:'Trial',
        access_token:'fixture',expires_at:'2099-12-31T00:00:00Z'}));
        localStorage.setItem('testos.theme','light')"""
    )
    page.goto("https://testos.invalid/ai-settings")

    def click(name: str) -> None:
        page.get_by_role("button", name=name, exact=True).first.click()

    click("DeepSeek")
    page.locator("#connection-name").fill("Team A")
    page.locator("#model-name").fill("fixture-team")
    page.locator("#model-key").fill("fixture")
    click("保存配置")
    page.locator(".model-item").filter(has_text="Team A").wait_for()
    assert page.locator("#model-key").input_value() == ""
    assert page.locator("#max-daily-plans").count() == 1
    click("测试真实连接")
    page.locator(".model-result").filter(has_text="fixture-team").wait_for()
    page.screenshot(path="work/models-web.png", animations="disabled")
    page.locator(".os-theme select").select_option("dark")
    page.set_viewport_size(dict(width=960, height=730))
    page.screenshot(path="work/models-web-dark.png", animations="disabled")
    # Compare the same saved profile without granting the browser native privileges.
    desktop = browser.new_page(viewport=dict(width=960, height=730))

    def fixture(req: dict[str, Any]) -> Any:
        if req["op"] == "assistant":
            assert req["task"] == "diagnose"
            if not req.get("digest"):
                return dict(digest="fixture-only", payload={}, endpoint="fixture")
            return dict(observation="Fixture observation", evidence="#1", next="Review")
        if req["op"] == "inspect":
            return dict(
                root="fixture",
                project="Trial",
                languages={},
                impact=dict(selected=[]),
                rules=[dict(text="Trial", source="README", line=1)],
                tests=["test.py"],
                plans=[],
                static=dict(detected=0, total=0),
                mutation=[],
                targets=[],
                suite=dict(cases=1, gaps=[]),
                suitePlan=dict(cases=[dict(driver="pytest", test="test.py")], repetitions=1),
            )
        if req["op"] == "history":
            return [
                dict(
                    label="Trial",
                    time="2026-12-15",
                    result=dict(
                        report="trial",
                        gate="BLOCK",
                        cases=[dict(test="Trial", status="BLOCK", runs=[dict(status="ASSERTION")])],
                    ),
                )
            ]
        if req["op"] == "startup":
            return dict(recent=[], history=[], projects="fixture", probe="", url="")
        assert req["op"] == "models"
        return dict(
            active="a",
            items=[
                dict(
                    id="a",
                    model="fixture-team",
                    name="Team A",
                    url="https://api.deepseek.com",
                    hasKey=True,
                )
            ],
        )

    desktop.expose_function("fixture", fixture)
    desktop.add_init_script("""window.__TAURI__={core:{
        invoke:(_,args)=>window.fixture(args.request)}}""")
    desktop.goto(Path("apps/desktop/dist/index.html").resolve().as_uri())
    desktop.get_by_text("配置模型", exact=True).click()
    desktop.locator(".model-item").wait_for()
    for theme in ("light", "dark"):
        for client in (desktop, page):
            client.locator(".os-theme select").select_option(theme)
            client.locator(f'html[data-theme="{theme}"]').wait_for()
            client.screenshot(animations="disabled")
        for selector in (
            ".model-rail",
            ".model-detail",
            "#model-name",
            ".model-item",
            ".model-head .button-secondary",
            ".model-kicker",
        ):
            signature = """el=>{const s=getComputedStyle(el);
                return [s.backgroundColor,s.color,s.borderRadius,s.fontSize,s.padding,
                s.borderColor,s.display]}"""
            left = desktop.locator(selector).first.evaluate(signature)
            right = page.locator(selector).first.evaluate(signature)
            assert left == right, (theme, selector, left, right)
    desktop.locator(".os-brand").click()
    home = page.context.new_page()
    home.set_default_timeout(6000)
    home.route("**/*", serve)
    home.set_viewport_size(dict(width=960, height=730))
    home.goto("https://testos.invalid/console")
    for theme in ("light", "dark"):
        for client in (desktop, home):
            client.locator(".os-theme select").select_option(theme)
            client.locator(f'html[data-theme="{theme}"]').wait_for()
            client.locator(".os-app-tiles a").first.wait_for()
            client.locator(".os-intent-composer textarea").fill("Verify checkout")
            client.screenshot(
                path=f"work/home-{client == home and 'web' or 'desktop'}-{theme}.png",
                animations="disabled",
            )
        for selector in (
            ".os-rail",
            ".os-topbar",
            ".os-command",
            ".os-statusbar",
            ".os-home-hero",
            ".os-intent-composer",
            ".os-app-tiles",
        ):
            left = desktop.locator(selector).first.evaluate(signature)
            right = home.locator(selector).first.evaluate(signature)
            assert left == right, (theme, selector, left, right)
    failures: list[str] = []
    for client in (home, desktop):
        client.set_default_timeout(6500)
        client.on("pageerror", lambda err: failures.append(str(err)[:120]))
        client.set_viewport_size(dict(width=1280, height=800))

    def compare(area: str, selectors: list[str]) -> None:
        print("Checking", area, flush=True)
        for theme in ("light", "dark"):
            for client, platform in ((home, "web"), (desktop, "desktop")):
                client.locator(".os-theme select").select_option(theme)
                client.locator(f'html[data-theme="{theme}"]').wait_for()
                client.locator(selectors[0]).first.wait_for()
                client.screenshot(path=f"work/{area}-{platform}-{theme}.png", animations="disabled")
                assert client.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            for css in selectors:
                a = home.locator(css).first.evaluate(signature)
                b = desktop.locator(css).first.evaluate(signature)
                assert a == b, (area, theme, css, a, b)
            if area == "detail":
                for client in (home, desktop):
                    client.mouse.move(0, 0)
                    client.locator(".driver-detail-modal").evaluate(
                        "el=>Promise.all(el.getAnimations({subtree:true}).filter(a=>a.effect.getTiming().iterations!==Infinity).map(a=>a.finished.catch(()=>{})))"
                    )
                # Compare the modal radius separately. Its rounded clip includes pixels
                # from outside the footer, which vary with the underlying page.
                assert (
                    len(
                        {
                            client.locator(".driver-detail-modal").evaluate(
                                "node => getComputedStyle(node).borderRadius"
                            )
                            for client in (home, desktop)
                        }
                    )
                    == 1
                )
                captures: list[bytes] = []
                for client in (home, desktop):
                    style = client.add_style_tag(
                        content=".driver-detail-modal{border-radius:0!important;height:640px!important;display:flex!important;flex-direction:column!important}.driver-detail-content{flex:1!important}"
                    )
                    try:
                        client.evaluate(
                            "async()=>{await document.fonts.ready;"
                            "await new Promise(resolve=>requestAnimationFrame("
                            "()=>requestAnimationFrame(resolve)))}"
                        )
                        captures.append(
                            client.locator(".driver-detail-footer").screenshot(
                                path=f"work/footer-{theme}-{len(captures)}.png",
                                animations="disabled",
                            )
                        )
                    finally:
                        style.evaluate("node=>node.remove()")
                assert captures[0] == captures[1], (area, theme, "footer pixels")
            assert not failures, failures

    for client in (home, desktop):
        client.keyboard.press("Control+k")
        client.locator(".os-launch-search input").fill("AI")
    compare("launcher", [".os-launch-search", ".os-launch-grid"])
    for client in (home, desktop):
        client.keyboard.press("Escape")
    desktop.locator(".os-rail").get_by_text("项目", exact=True).click()
    desktop.locator('[data-page="projects"] .workspace-card').wait_for()
    desktop.locator(".os-brand").click()
    desktop.get_by_text("订单重试回归", exact=True).first.click()
    home.goto("https://testos.invalid/workspaces")
    compare("projects", [".workspace-card", ".workspace-head", ".project-row"])
    for path, nav, area, selectors in [
        ("ai-tests", "测试任务", "tasks", ["#ai-goal", ".ai-intent", ".ai-task-area"]),
        ("test-design", "测试资产", "assets", [".shared-records td", ".toolbar .button"]),
        (
            "drivers",
            "驱动中心",
            "drivers",
            [".shared-records td", ".metric-card", ".shared-records button"],
        ),
        ("runs", "测试报告", "history", [".shared-records td", ".shared-records th"]),
    ]:
        desktop.locator(".os-rail").get_by_text(nav, exact=True).click()
        home.goto("https://testos.invalid/" + path)
        compare(area, selectors)
        if area == "drivers":
            for client in (desktop, home):
                client.locator(".shared-records button").first.click()
                client.locator(".driver-detail-modal").wait_for()
                client.locator(".driver-detail-tabs button").first.focus()
            compare(
                "detail",
                [".driver-detail-hero", ".driver-detail-tabs", ".driver-detail-footer button"],
            )
            for client in (desktop, home):
                client.locator(".driver-detail-footer button").click()
    for client in (desktop, home):
        assert not client.locator(".ui-studio input[type=url]").count()
        assert client.locator(".tour-archive").is_visible()
        assert client.locator(".os-system-break + :is(button,a)").inner_text().strip() == "驱动中心"
        assert client.locator(".os-rail .lucide-list-checks").count() == 1
        assert client.locator(".os-rail .lucide-sparkles").count() == 1
        labels = client.locator(".os-rail > :is(button,a) span").all_text_contents()
        expected = "首页 新建测试 项目 测试任务 执行中心 测试资产 问题中心 测试报告 驱动中心"
        assert labels[:11] == expected.split() + ["Agent 集成", "设置"], labels
    desktop.locator(".os-rail").get_by_text("新建测试", exact=True).click()
    home.locator(".agent-toggle").click()
    home.locator(".agent-panel textarea").fill("检查网站布局")
    home.locator(".agent-plan").click()
    home.get_by_text("采用草案", exact=True).wait_for()
    assert home.locator(".wf-ai textarea").first.input_value() == "检查网站布局"
    assert not home.locator(".wf-review,.wf-result").count()
    home.goto("https://testos.invalid/new-test")
    for client, platform in ((home, "web"), (desktop, "desktop")):
        start = client.locator(".test-start")
        start.locator(".wf-tile").first.wait_for()
        assert not start.locator(".ui-studio").count()
        start.screenshot(path=f"work/studio-start-{platform}.png", animations="disabled")
        start.locator("textarea").fill("先运行代码测试，再检查网页布局")
        start.get_by_text("本机匹配模板", exact=True).click()
        assert "代码测试 → UI 自动巡检 → 汇总报告" in start.inner_text()
        start.get_by_text("采用草案", exact=True).click()
        assert start.locator(".wf-node").count() == 3
        assert not start.locator(".wf-result").count()
        start.get_by_text("返回测试方式", exact=True).click()
        start.get_by_text("自定义工作流", exact=True).click()
        assert start.locator(".wf-node").count() == 2
        card = start.locator(".wf-node").first
        before = card.bounding_box()
        assert before
        for cancel in (True, False):
            x, y = before["x"] + 80, before["y"] + 85
            client.mouse.move(x, y)
            client.mouse.down()
            client.mouse.move(x - 55, y - 125, steps=6)
            if cancel:
                client.keyboard.press("Escape")
            client.mouse.up()
            if not cancel:
                moved = card.bounding_box()
                assert moved and abs(moved["y"] - before["y"] + 125) < 2
                assert abs(moved["x"] - before["x"] + 55) < 2
                start.get_by_text("撤销", exact=True).click()
            assert card.bounding_box() == before
        start.get_by_label("output 1", exact=True).click()
        start.get_by_label("input 2", exact=True).click()
        assert start.locator(".wf-board > svg > path").count() == 0
        start.get_by_text("撤销", exact=True).click()
        assert start.locator(".wf-board > svg > path").count() == 1
        start.get_by_text("节点库", exact=True).click()
        start.locator(".flow-library").get_by_text("代码测试", exact=True).click()
        assert start.locator(".wf-node").count() == 3
        start.get_by_label("output 1", exact=True).click()
        start.get_by_label("input 3", exact=True).click()
        start.get_by_label("output 3", exact=True).click()
        start.get_by_label("input 1", exact=True).click()
        assert "循环依赖" in start.inner_text()
        start.get_by_text("撤销", exact=True).click()
        start.get_by_text("撤销", exact=True).click()
        start.get_by_text("保存新版本", exact=True).click()
        for theme in ("light", "dark"):
            client.locator(".os-theme select").select_option(theme)
            client.locator(f'html[data-theme="{theme}"]').wait_for()
            start.screenshot(
                path=f"work/studio-graph-{platform}-{theme}.png", animations="disabled"
            )
            assert client.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        start.get_by_text("返回测试方式", exact=True).click()
        start.locator(".wf-row").first.click()
        assert start.locator(".wf-node").count() == 2
        start.get_by_text("返回测试方式", exact=True).click()
        start.locator(".wf-tile").filter(has_text="UI 自动巡检").click()
        panel = client.locator(".ui-studio")
        panel.wait_for()
        assert panel.locator(".tour-plan li").count() == 4
        panel.locator(".tour-plan li button").nth(2).click()
        assert "不点击按钮" in panel.locator(".tour-detail").inner_text()
        panel.locator(".tour-plan li button").nth(2).click()
        panel.locator("input[type=url]").fill("http://127.0.0.1:3001/")
        assert "127.0.0.1" in panel.locator(".tour-plan").inner_text()
        panel.get_by_text("追加窄屏", exact=True).first.click()
        assert "追加窄屏" in panel.locator(".tour-plan").inner_text()
        assert panel.get_by_text("开始巡检", exact=True).is_disabled()
        for theme in ("light", "dark"):
            client.locator(".os-theme select").select_option(theme)
            client.locator(f'html[data-theme="{theme}"]').wait_for()
            panel.screenshot(path=f"work/ui45-{platform}-{theme}.png", animations="disabled")
            assert client.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    if os.getenv("TESTOS_RUN_GUI_INTEGRATION") == "1":
        paired_inspection(home)
    workflow_fixture = True
    home.goto("https://testos.invalid/new-test")
    form = home.locator(".test-start")
    form.locator(".wf-tile").filter(has_text="性能测试").click()
    form.locator("aside select").select_option("perf")
    form.get_by_label("构建版本").fill("testing")
    form.get_by_label("Commit SHA").fill("a" * 40)
    form.get_by_text("预览并执行", exact=True).click()
    assert form.get_by_text("运行工作流", exact=True).is_disabled()
    assert not any(p.endswith("/regressions/perf/execute") for p in requested)
    form.locator(".wf-box input[type=checkbox]").last.check()
    form.get_by_text("运行工作流", exact=True).click()
    form.locator(".wf-result").filter(has_text="trial").wait_for()
    home.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
    home.locator(".wf-grid").first.wait_for()
    home.locator(".os-rail").get_by_text("新建测试", exact=True).click()
    form.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
    form.locator(".wf-result").filter(has_text="BLOCK").wait_for(timeout=20000)
    assert form.locator(".wf-result").count() == 2
    assert sum(p.endswith("/regressions/perf/execute") for p in requested) == 1
    print("Approved team regression adapter with fixture API OK", flush=True)
    workflow_fixture = False
    home.goto("https://testos.invalid/regressions")
    desktop.locator(".os-rail").get_by_text("测试报告", exact=True).click()
    for client in (desktop, home):
        client.get_by_text("多轮性能对比", exact=True).click()
        client.get_by_label("导入性能对比").set_input_files(
            {
                "name": "comparison.json",
                "mimeType": "application/json",
                "buffer": b'{"gate":"BLOCK","rounds":3,"plan_hash":"fixture","warnings":[],'
                b'"runs":[],"metrics":[{"name":"operation_orders.p95","mode":"relative",'
                b'"before":100,"after":125,"change":0.25,"limit":0.1,"status":"REGRESSION"}]}',
            }
        )
        for theme in ("light", "dark"):
            client.locator(".os-theme select").select_option(theme)
            client.locator(f'html[data-theme="{theme}"]').wait_for()
            client.get_by_role("cell", name="REGRESSION", exact=True).wait_for()
            assert client.get_by_text("25%", exact=True).is_visible()
            client.get_by_text("多轮性能对比", exact=True).locator("..").screenshot(
                path=f"work/w42-{'web' if client == home else 'desktop'}-{theme}.png"
            )
    home.goto("https://testos.invalid/workspace?run=trial")
    desktop.locator(".shared-records button").first.click()
    compare("checks", [".ws-check-list button", ".ws-failure-banner", ".ws-toolbar", ".ws-tabs"])
    for client in (home, desktop):
        client.set_viewport_size(dict(width=1100, height=760))
        panel = client.locator(".ws-assistant")
        before = panel.bounding_box()
        assert before and before["width"] >= 280 and before["x"] + before["width"] <= 1101, before
        divider = client.locator(".ws-divider-assistant")
        handle = divider.bounding_box()
        assert handle
        x = handle["x"] + handle["width"] / 2
        y = handle["y"] + handle["height"] / 2
        client.mouse.move(x, y)
        client.mouse.down()
        client.mouse.move(x - 36, y, steps=4)
        client.mouse.up()
        dragged = panel.bounding_box()
        assert dragged and dragged["width"] >= before["width"] + 30, (before, dragged)
        divider.press("ArrowLeft")
        after = panel.bounding_box()
        assert after and after["width"] > dragged["width"], (before, after)
        client.get_by_role("button", name="收起上下文助手").click()
        panel.wait_for(state="hidden")
        client.get_by_role("button", name="切换上下文助手").click()
        panel.wait_for()
        client.set_viewport_size(dict(width=1280, height=800))
    home.get_by_role("button", name="AI 诊断", exact=True).click()
    desktop.get_by_role("button", name="预览发送内容", exact=True).click()
    desktop.get_by_role("button", name="确认发送", exact=True).click()
    for client in (home, desktop):
        client.get_by_text("Fixture observation", exact=True).scroll_into_view_if_needed()
    assert (
        desktop.locator(".ws-assistant").get_by_text("AI 诊断 · fixture-team", exact=True).count()
        == 1
    )
    compare("diagnosis", ['.ws-assistant-card[aria-live="polite"]', ".ws-assistant-content"])
    for client in (home, desktop):
        client.locator(".ws-tabs button").nth(2).click()
    compare("report", [".ws-report-fields", ".ws-verdict", ".ws-section-head"])
    home.locator(".agent-toggle").click()
    agent = home.locator(".agent-panel")
    agent.locator(".agent-local").click()
    agent.locator("textarea").fill("Explain this report")
    agent.get_by_text("预览问题").click()
    agent.get_by_text("确认发送", exact=True).click()
    agent.get_by_text("Test response").wait_for()
    home.screenshot(path="work/assistant-web.png", animations="disabled")
    home.keyboard.press("Escape")
    agent.wait_for(state="hidden")
    for client in (desktop, home):
        client.locator(".ws-tabs button").first.click()
        assert client.locator(".ws-tabs button").first.get_attribute("aria-selected") == "true"
    assert not failures, failures
    home.close()
    desktop.close()
    print("Shared Web and desktop style checks OK")
    for width in (960, 820, 390):
        page.set_viewport_size(dict(width=width, height=760))
        assert page.locator(".model-console").evaluate("el=>el.scrollWidth<=el.clientWidth+1"), (
            width
        )
    page.locator("#model-url").fill("https://other.invalid")
    click("保存配置")
    page.locator(".model-result[data-kind=error]").wait_for()
    assert len(rows) == 1 and next(iter(rows.values()))["base_url"] == "https://api.deepseek.com"
    click("撤销修改")
    click("删除连接")
    click("确认删除")
    page.locator(".model-item").wait_for(state="hidden")
    assert not rows
    admin = False
    requested.clear()
    page.reload()
    page.get_by_text("只有空间管理员可以配置模型服务和测试授权。").wait_for()
    assert not any(p.endswith("/ai/providers") for p in requested)
    browser.close()
    print("Web model UI, role restrictions and responsive layout OK")
