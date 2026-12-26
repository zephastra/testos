"""Run the shared production pages with local, deterministic HTTP responses."""

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import Locator, Route, sync_playwright

build = Path("apps/web/.next").resolve()
rows: dict[str, dict[str, Any]] = {}
admin = True
requested: list[str] = []
workflow_fixture = False


def serve(route: Route) -> None:
    req = route.request
    path = urlsplit(req.url).path
    if req.headers.get("rsc") == "1" and path in (
        "/drivers", "/extensions", "/new-test", "/console", "/runs", "/issues",
        "/execution", "/workspaces", "/test-design", "/ai-tests",
    ):
        route.fulfill(path=build / f"server/app{path}.rsc", content_type="text/x-component")
        return
    if req.resource_type == "document" and path in (
        "/ai-settings",
        "/console",
        "/drivers",
        "/extensions",
        "/test-design",
        "/workspaces",
        "/ai-tests",
        "/runs",
        "/execution",
        "/issues",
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
        if path.endswith("/project-summaries") and req.method=="POST":
            body=req.post_data_json
            assert isinstance(body, dict)
            assert set(body) <= set(
                "project_id task_id run_id version_id digest state created_at blocked steps".split()
            )
            assert body["project_id"]=="project" and body["state"]=="blocked"
            response={"created":True}
        if path.endswith("/projects"):
            response = [dict(id="project", name="Trial", workspace_id="local")]
        if path.endswith("/drivers"):
            response = [
                dict(
                    manifest=dict(id="playwright", name="Playwright", engine="Chromium",
                                  kinds=["browser"], version="0.3.0"),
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
                title="Local frozen workload", scenario=dict(kind="performance",
                    stages=[dict(duration="2m",target=15)],
                    slo=[dict(metric="p95",expression="< 450 ms")])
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
            # The local pairing archive spans projects. Explicitly switch to all.
            client.locator(".px-switch").click()
            client.locator(".px-menu").get_by_text("全部项目",exact=True).click()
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
            client.get_by_text("详细巡检工具",exact=True).click()
            client.get_by_text("打开详细巡检",exact=True).click()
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
        if req["op"] == "ui_tour":
            if req["action"] == "browser_info":
                return dict(versions=[], present=True, bundled=True, version="1.65.3")
            if req["action"] == "engine_list":
                return dict(configured=True, system=False, active="1.0.0", versions=[
                    dict(version="1.0.0", sha="1"*64, installed=True, valid=True),
                    dict(version="2.0.0", sha="2"*64, installed=False, valid=False)])
            if req["action"] == "driver_check":
                return dict(ok=True, version="125.0")
            raise AssertionError(req["action"])
        if req["op"] == "assistant":
            assert req["task"] == "diagnose"
            if not req.get("digest"):
                return dict(digest="fixture-only", payload={}, endpoint="fixture")
            return dict(observation="Fixture observation", evidence="#1", next="Review")
        if req["op"] == "pick":
            return "fixture"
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
    desktop.locator(".os-rail").get_by_text("设置",exact=True).click()
    desktop.locator(".model-item").wait_for()
    mark_svg = Path("packages/ui/testos.svg").read_bytes()
    assert Path("apps/web/public/favicon.svg").read_bytes() == mark_svg
    for theme in ("light", "dark"):
        for client in (desktop, page):
            client.locator(".os-theme select").select_option(theme)
            client.locator(f'html[data-theme="{theme}"]').wait_for()
            mark = client.locator(".os-brand .testos-mark")
            mark.evaluate("img => img.decode()")
            assert mark.evaluate("img => img.naturalWidth > 0 && img.width === img.height")
            client.screenshot(animations="disabled")
        desktop_mark = desktop.locator(".testos-mark").screenshot()
        assert desktop_mark == page.locator(".testos-mark").screenshot()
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
            if client == desktop:
                assert not client.locator(".space-switch, .syncbutton").count()
                assert "团队" not in client.locator("body").inner_text()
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

    for client in (home, desktop):
        composer = client.locator(".os-intent-composer")
        composer.locator("textarea").fill("测试网站 http://127.0.0.1:8123/orders，检查手机布局")
        if client==desktop:
            composer.get_by_label("起草方式").select_option("manual")
        composer.locator("button[type=submit]").click()
        client.locator(".mission").wait_for()
        assert not client.locator(".ui-studio").count()
        client.get_by_text("检查网站",exact=True).click()
        panel = client.locator(".flow-inspector")
        entry = panel.locator("input[type=url]")
        entry.wait_for()
        assert entry.input_value() == "http://127.0.0.1:8123/orders"
        assert client.locator(".wf-node").count() == 2
        assert not client.locator(".ui-studio").count()
        mobile = panel.get_by_label("追加窄屏",exact=True)
        assert not mobile.is_checked()
        mobile.check()
        assert mobile.is_checked()
        platform = "web" if client == home else "desktop"
        def fixed_footer(target: Locator = panel) -> bool:
            return bool(target.evaluate("""p=>{
                const body=p.querySelector('.node-scroll'), foot=p.querySelector('.node-footer')
                const y=foot.getBoundingClientRect().top
                body.scrollTop=body.scrollHeight
                return Math.abs(foot.getBoundingClientRect().bottom
                    -p.getBoundingClientRect().bottom)<2 &&
                    foot.getBoundingClientRect().top===y && p.scrollWidth<=p.clientWidth+1 &&
                    body.scrollWidth<=body.clientWidth+1 && p.scrollHeight<=p.clientHeight+1
            }"""))
        for width, height, theme in [(960,600,"light"),(1440,900,"dark"),(1280,800,"dark")]:
            client.set_viewport_size(dict(width=width,height=height))
            client.locator(".os-theme select").select_option(theme)
            panel.locator(".node-scroll").evaluate("p=>p.scrollTop=0")
            client.screenshot(path=f"work/nodes-{platform}-{width}.png", animations="disabled")
            assert fixed_footer(), (platform, width, panel.inner_text())
        panel.get_by_text("输入输出",exact=True).click()
        assert "输出" in panel.inner_text() and fixed_footer()
        panel.locator(".input-port-row").filter(has_text="测试需求").click()
        source = panel.locator(".input-editor[open]")
        source.get_by_text("粘贴需求原文", exact=True).click()
        source.get_by_label("粘贴需求原文", exact=True).fill("订单只能创建一次。\n不可采用的 token")
        source.get_by_role("button", name="提取候选验收条款").click()
        assert source.locator(".input-port-row").count() == 1
        source.locator(".input-port-row").click()
        assert source.locator("textarea[name=description]").input_value()=="订单只能创建一次。"
        panel.get_by_text("输入输出",exact=True).click()
        panel.locator(".input-port-row").filter(has_text="页面数据集").click()
        source.get_by_text("粘贴表格或 JSON", exact=True).click()
        source.get_by_label("粘贴表格或 JSON", exact=True).fill("path\tname\n/cart\tCart")
        source.get_by_role("button", name="预览数据").click()
        source.get_by_role("button", name="应用映射").click()
        assert source.locator("textarea[name=value]").input_value()=="/cart"
        assert fixed_footer()
        assert not client.locator(".in-source").count()
        print(platform,"input ports and local requirement / table previews OK")
        panel.get_by_text("执行记录",exact=True).click()
        assert "尚无" in panel.inner_text() and fixed_footer()
        panel.get_by_text("配置",exact=True).click()
        assert not panel.locator("input[type=password]").count()
        client.get_by_label("工作流属性",exact=True).click()
        assert panel.locator("input[type=password]").count() == int(client == home)
        client.locator(".wf-node[data-kind=ui] .wf-body").click()
        assert mobile.is_checked()
        client.get_by_text("节点库",exact=True).click()
        library = client.locator(".flow-library")
        assert library.locator(".node-group").count()==4
        assert library.locator(".node-group.in-library .wf-row").count()==6
        assert not library.locator(".ext-menu").count()
        assert library.locator(".node-group .wf-row").evaluate_all("""rows=>{
            const first=rows[0].getBoundingClientRect();
            return rows.every((el,i)=>{
              const r=el.getBoundingClientRect();
              return r.x===first.x && r.width===first.width &&
                (!i||r.top>=rows[i-1].getBoundingClientRect().bottom-0.5);
            });
        }""")
        client.screenshot(path=f"work/w51-node-library-{platform}.png",animations="disabled")
        library.locator(".in-library .node-group-title").click()
        assert not library.locator(".in-option").count()
        library.locator("input").fill("需求")
        assert library.locator(".in-option").count()==1
        library.locator("input").fill("")
        library.locator(".in-library .node-group-title").click()
        tools=client.locator(".flow-stage .wf-tools")
        tools.get_by_text("模板库",exact=True).click()
        templates=client.locator(".flow-templates")
        assert not library.count()
        templates.get_by_label("搜索模板").fill("missing-template-111")
        templates.get_by_text("暂无匹配模板",exact=True).wait_for()
        templates.get_by_label("搜索模板").fill("")
        client.screenshot(path=f"work/w51-templates-{platform}.png",animations="disabled")
        tools.get_by_text("步骤",exact=True).click()
        sheet=client.locator(".flow-list")
        assert sheet.locator(".step-record").count()==2 and not templates.count()
        client.screenshot(path=f"work/w51-steps-{platform}.png",animations="disabled")
        # Shrink the usable stage with its inspector open. A clipped icon must not
        # leave the title in a 32 px grid track, and the two top bars must stay clear.
        previous_size = client.viewport_size
        assert previous_size
        locale = client.locator(".os-language select")
        for language in ("en-US", "zh-CN"):
            locale.select_option(language, force=True)
            for width in (390, 870, 980):
                client.set_viewport_size(dict(width=width, height=720))
                client.wait_for_function("""() => {
                    const stage=document.querySelector('.flow-stage');
                    const narrow=stage.clientWidth<=475;
                    return stage.dataset.slim===String(narrow);
                }""")
                assert sheet.locator(".step-description").first.evaluate(
                    "n=>n.clientWidth>=120 && n.scrollWidth<=n.clientWidth+1"
                ), (platform, language, width)
                assert client.locator(".test-start[data-mode=graph]").evaluate("""w=>{
                    const rect=s=>w.querySelector(s).getBoundingClientRect();
                    return rect(':scope > header button').right <= rect('.wf-project-badge').left &&
                      rect('.wf-tools').bottom <= rect('.flow-list').top &&
                      rect('.wf-actions .button-primary').right<=innerWidth &&
                      [...w.querySelectorAll('.wf-actions button')].every(
                        el=>el.scrollWidth<=el.clientWidth+1 && el.scrollHeight<=el.clientHeight+1
                      );
                }"""), (platform, language, width)
                if language=="en-US" and width==870:
                    client.screenshot(path=f"work/w51-narrow-en-{platform}.png",animations="disabled")
        client.set_viewport_size(previous_size)
        sheet.locator(".step-chip").first.click()
        assert mobile.is_checked()
        tools.get_by_text("画布",exact=True).click()
        tools.get_by_text("节点库",exact=True).click()
        library.get_by_text("汇总报告",exact=True).click()
        assert not panel.locator(".node-delete").count() and fixed_footer()
        assert client.locator(".wf-node").count()==2
        client.locator(".wf-node[data-kind=ui] .wf-body").click()
        titles = ["UI 验收断言","代码测试","性能测试"]
        if client == home:
            titles.append("业务回归")
        for title in titles:
            client.get_by_text("节点库",exact=True).click()
            if client == desktop:
                assert "业务回归" not in library.inner_text()
                assert "团队" not in library.inner_text()
            library.get_by_text(title,exact=True).click()
            assert panel.locator(".node-header strong").inner_text()==title
            assert fixed_footer(), (platform,title,panel.inner_text())
            assert not panel.locator("input[type=password]").count()
            assert not panel.get_by_label("Commit SHA").count()
            panel.locator(".node-delete").click()
            assert client.locator(".wf-node").count()==2
            client.get_by_text("撤销",exact=True).click()
            assert client.locator(".wf-node").count()==3
            client.get_by_text("撤销",exact=True).click()
            assert client.locator(".wf-node").count()==2
        client.locator(".wf-node[data-kind=ui] .wf-body").click()
        panel.get_by_text("请 Agent 解读此节点",exact=True).click()
        agent_panel=client.locator(".agent-panel")
        agent_panel.locator(".agent-context").filter(has_text="UI 自动巡检").wait_for()
        agent_panel.get_by_label("关闭助手").click()
        assert mobile.is_checked()
        client.get_by_text("返回测试方式",exact=True).click()
        client.locator(".mission").wait_for()
        client.locator(".os-brand").first.click()
        composer.wait_for()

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
    desktop.get_by_text("本机工程",exact=True).click()
    desktop.locator(".workspace-card").first.wait_for()
    desktop.keyboard.press("Escape")
    desktop.locator(".os-brand").click()
    desktop.get_by_text("打开项目", exact=True).first.click()
    home.goto("https://testos.invalid/workspaces")
    desktop.locator(".pc-head").wait_for()
    if desktop.locator(".pc-drawer").count():
        desktop.keyboard.press("Escape")
    compare("project-pages", [".pc-head h1", ".pc-tools label", ".pc-seg"])
    desktop.get_by_text("本机工程",exact=True).click()
    home.get_by_text("工作空间管理",exact=True).click()
    compare("projects", [".workspace-card", ".workspace-head", ".project-row"])
    for client in (home,desktop):
        client.keyboard.press("Escape")
    for path, nav, area, selectors in [
        ("ai-tests", "测试任务", "tasks", ["#ai-goal", ".ai-intent", ".ai-task-area"]),
        ("test-design", "测试资产", "assets", [".shared-records td", ".pc-library nav"]),
        (
            "drivers",
            "驱动中心",
            "drivers",
            [".dc-row h2", ".dc-tabs button", ".dc-manage"],
        ),
        ("runs", "测试报告", "history", [".pc-external .pc-ident", ".pc-external .pc-badge"]),
    ]:
        desktop.locator(".os-rail").get_by_text(nav, exact=True).click()
        home.goto("https://testos.invalid/" + path)
        if area == "tasks":
            compare("task-pages", [".pc-head h1", ".pc-tools label"])
            desktop.get_by_text("项目补测",exact=True).click()
            home.get_by_text("浏览器业务计划",exact=True).click()
        if area == "assets":
            desktop.get_by_text("从当前目录创建项目",exact=False).first.click()
            home.locator(".pc-library nav").get_by_text("测试需求",exact=True).click()
            home.locator(".pc-unowned summary").filter(has_text="关联历史资产").click()
            home.locator(".pc-unowned").get_by_text("关联项目",exact=True).first.click()
            home.locator(".os-decision[open] .decision-accept").click()
            home.locator(".shared-records td").first.wait_for()
            desktop.locator(".pc-library nav").get_by_text("候选需求",exact=True).click()
        if area=="history":
            for client in (home,desktop):
                client.locator(".pc-unowned > summary").click()
        compare(area, selectors)
        if area == "assets":
            assert not desktop.get_by_text("管理团队需求、用例与数据").count()
            assert home.locator(".toolbar .button").count()
            home.locator(".pc-library .shared-records td:first-child .pc-link").first.click()
            home.locator(".lib-detail").wait_for()
            home.keyboard.press("Escape")
            home.locator(".lib-detail").wait_for(state="detached")
        if area == "tasks":
            for client in (home,desktop):
                client.keyboard.press("Escape")
        if area == "drivers":
            assert not desktop.get_by_text("团队驱动", exact=True).count()
            for client in (desktop, home):
                assert not client.locator(".metric-card,.wf-tile,.workspace-card").count()
                client.locator(".dc-manage").first.click()
                client.locator(".driver-detail-modal").wait_for()
                client.locator(".driver-detail-tabs button").first.focus()
            compare(
                "detail",
                [".driver-detail-hero", ".driver-detail-tabs", ".driver-detail-footer button"],
            )
            for client in (desktop, home):
                box=client.locator(".driver-detail-modal").bounding_box()
                assert box and abs(box["x"]+box["width"]-1280)<2, box
                client.locator(".driver-detail-footer button").click()
            assert desktop.locator(".dc-row").count()==2
            desktop.locator(".dc-tools input").fill("k6")
            assert desktop.locator(".dc-row").count()==1
            desktop.locator(".dc-tools input").fill("")
            desktop.locator(".dc-tabs").get_by_text("运行环境",exact=True).click()
            assert desktop.locator(".dc-row h2").inner_text()=="Node.js"
            desktop.locator(".dc-tabs").get_by_text("更新",exact=False).click()
            assert desktop.locator(".dc-row").count()==2
            desktop.locator(".dc-tabs button").first.click()
            desktop.locator(".dc-row[data-engine=playwright]").get_by_text("自检",exact=True).click()
            desktop.locator(".dc-state").filter(has_text="就绪").wait_for()
            for width in (960,1440):
                desktop.set_viewport_size(dict(width=width,height=760))
                assert desktop.locator(".dc").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                desktop.screenshot(path=f"work/drivers-{width}.png")
            desktop.set_viewport_size(dict(width=1280,height=800))
    for client in (desktop, home):
        assert not client.locator(".ui-studio input[type=url]").count()
        assert client.locator(".tour-archive").is_visible()
        assert client.locator(".os-system-break + :is(button,a)").inner_text().strip() == "驱动中心"
        assert client.locator(".os-rail .lucide-list-checks").count() == 1
        assert client.locator(".os-rail .lucide-sparkles").count() == 1
        labels = client.locator(".os-rail > :is(button,a) span").all_text_contents()
        expected = "首页 新建测试 项目 测试任务 执行中心 测试资产 问题中心 测试报告 驱动中心"
        assert labels == expected.split() + ["扩展中心", "Agent 集成", "设置", "应用"], labels
    desktop.locator(".os-rail").get_by_text("新建测试", exact=True).click()
    home.locator(".agent-toggle").click()
    home.locator(".agent-panel textarea").fill("检查网站布局")
    home.locator(".agent-controls select").first.select_option("draft")
    home.locator(".agent-controls + footer .button-primary").click()
    home.locator(".mission").wait_for()
    assert home.locator(".wf-ai textarea").first.input_value() == "检查网站布局"
    assert not home.locator(".wf-review,.wf-result").count()
    home.goto("https://testos.invalid/new-test")
    for client, platform in ((home, "web"), (desktop, "desktop")):
        start = client.locator(".test-start")
        start.locator(".wf-tile").first.wait_for()
        assert not start.locator(".ui-studio").count()
        start.screenshot(path=f"work/studio-start-{platform}.png", animations="disabled")
        start.locator("textarea").fill("先运行代码测试，再检查网页布局")
        start.get_by_text("手动选择步骤", exact=True).click()
        for kind in ("代码测试","UI 自动巡检"):
            start.locator(".manual-steps").get_by_text("+ "+kind,exact=True).click()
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
        assert start.locator(".react-flow__edge").count() == 0
        start.get_by_text("撤销", exact=True).click()
        start.locator(".react-flow__edge").wait_for()
        assert start.locator(".react-flow__edge").count() == 1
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
        client.get_by_text("详细巡检工具",exact=True).click()
        client.get_by_text("打开详细巡检",exact=True).click()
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
    home.locator(".os-rail").get_by_text("扩展中心", exact=True).click()
    home.wait_for_url("**/extensions")
    center = home.locator("main .dc[data-page=extensions]")
    center.get_by_role("heading", name="扩展中心").wait_for()
    assert home.locator(".os-rail .active").inner_text().strip() == "扩展中心"
    assert not home.locator("dialog[open]").count()
    home.reload()
    center.locator(".dc-row").first.wait_for()
    if os.getenv("TESTOS_LIVE_REGISTRY") == "1":
        public = "https://testos.zephastra.com/registry/**"
        home.route(public, lambda route: route.continue_())
        center.get_by_text("刷新市场",exact=True).click()
        center.locator('[data-registry="online"]').wait_for(timeout=20000)
        assert center.locator("[data-package]").count()>=5
        home.reload()
        center.get_by_text("已验证缓存",exact=False).wait_for()
        home.route(public, lambda route: route.abort())
        center.get_by_text("刷新市场",exact=True).click()
        center.locator('[data-registry="unavailable"]').wait_for()
        assert "已验证缓存" in center.locator("[data-registry]").inner_text()
        print("Production registry and offline Web cache OK")
    for theme in ("dark", "light"):
        home.locator(".os-theme select").select_option(theme)
        home.locator(f'html[data-theme="{theme}"]').wait_for()
        scope = center.locator(".dc-tools select")
        scope.select_option("measure")
        center.locator('[data-package="testos.quality"]').wait_for()
        assert not center.locator('[data-package="testos.http"]').count()
        center.get_by_role("searchbox").fill("quality")
        assert center.locator(".dc-row").count()==1
        center.get_by_role("searchbox").fill("")
        scope.select_option("")
    home.screenshot(path="work/extensions-web.png")
    center.get_by_text("Browser Toolkit", exact=True).click()
    center.get_by_text("安装", exact=True).click()
    home.locator(".os-decision[open] .decision-accept").click()
    center.get_by_text("停用", exact=True).wait_for()
    home.screenshot(path="work/extension-detail-web.png")
    home.keyboard.press("Escape")
    center.locator(".ext-detail").wait_for(state="detached")
    home.locator(".os-rail").get_by_text("新建测试", exact=True).click()
    home.locator(".test-start .ext-menu summary").first.click()
    home.locator(".ext-menu").get_by_text("窄屏适配检查", exact=True).first.click()
    home.locator(".react-flow__node").first.wait_for()
    assert home.locator(".react-flow__node").count() == 2
    home.locator(".wf-tools").get_by_text("模板库", exact=True).click()
    library = home.locator(".flow-templates")
    library.get_by_text("已安装", exact=True).click()
    installed = library.locator("article").filter(has_text="窄屏适配检查")
    installed.get_by_text("插入模板", exact=True).click()
    home.wait_for_function("document.querySelectorAll('.react-flow__node').length===3")
    assert not home.locator(".wf-review").count()
    home.get_by_text("撤销", exact=True).first.click()
    home.wait_for_function("document.querySelectorAll('.react-flow__node').length===2")
    home.goto("https://testos.invalid/new-test")
    print("Web extension discovery, installation and compilation OK")
    home.locator(".wf-tile").filter(has_text="联合验证").click()
    panel=home.locator(".wf-sequence")
    guided=panel.locator(".wf-guided")
    guided.locator("summary").click()
    assert "--generate create --records 1 --updates 1" in guided.inner_text()
    guided.get_by_label("操作范围").select_option("delete")
    guided.get_by_label("每条修改次数").select_option("4")
    assert "--generate delete --records 1 --updates 4" in guided.inner_text()
    guided.get_by_label("新记录数").select_option("2")
    assert "--generate delete --records 2 --updates 1" in guided.inner_text()
    assert guided.get_by_label("每条修改次数").locator("option").count()==1
    assert not guided.locator("button").count()
    for theme in ("light","dark"):
        home.locator(".os-theme select").select_option(theme,force=True)
        home.locator(f'html[data-theme="{theme}"]').wait_for()
        assert guided.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        guided.screenshot(path=f"work/sequence-guided-web-{theme}.png",animations="disabled")
    guided.locator("summary").click()
    panel.get_by_text("编排操作并生成命令").click()
    for op, n in (("create", 3), ("update", 4), ("delete", None)):
        panel.get_by_label("操作类型").select_option(op)
        if n:
            panel.get_by_label("样本数值").fill(str(n))
        panel.get_by_text("添加操作", exact=False).first.click()
    assert "--step create:1:3 --step update:1:4 --step delete:1" in panel.inner_text()
    assert not panel.get_by_text("生成并绑定计划").count()
    for theme in ("light","dark"):
        home.locator(".os-theme select").select_option(theme,force=True)
        home.locator(f'html[data-theme="{theme}"]').wait_for()
        assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    panel.get_by_text("撤回最后一步").click()
    assert "--step delete" not in panel.inner_text()
    field = panel.get_by_label("本机计划引用")
    field.fill("text:"+"b"*63)
    assert panel.get_by_text("保存计划引用", exact=True).is_disabled()
    field.fill("text:"+"b"*64)
    panel.get_by_text("保存计划引用", exact=True).click()
    panel.get_by_text("text:"+"b"*64, exact=True).wait_for()
    for theme in ("light","dark"):
        home.locator(".os-theme select").select_option(theme,force=True)
        home.locator(f'html[data-theme="{theme}"]').wait_for()
        assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
    panel.get_by_text("重新配置",exact=True).click()
    panel.get_by_label("本机计划引用").fill("form:"+"a"*64)
    panel.get_by_text("保存计划引用", exact=True).click()
    panel.get_by_text("重新配置",exact=True).wait_for()
    for theme in ("light","dark"):
        home.locator(".os-theme select").select_option(theme,force=True)
        home.locator(f'html[data-theme="{theme}"]').wait_for()
        assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        home.screenshot(path=f"work/sequence-web-{theme}.png",animations="disabled")
    home.get_by_text("预览并执行", exact=True).click()
    home.locator('.wf-review [data-code="VERIFICATION"]').wait_for()
    assert not home.locator(".wf-review input").count()
    home.goto("https://testos.invalid/new-test")
    print("Local verification fails closed on Web OK")
    form = home.locator(".test-start")
    form.locator(".wf-tile").filter(has_text="性能测试").click()
    form.locator("aside select").select_option("perf")
    assert "15 VU" in form.locator(".node-scroll").inner_text()
    assert "< 450 ms" in form.locator(".node-scroll").inner_text()
    home.screenshot(path="work/node-performance-web.png")
    assert not form.get_by_label("构建版本").count()
    form.locator(".node-settings-link").click()
    form.get_by_label("构建版本").fill("testing")
    form.get_by_label("Commit SHA").fill("a" * 40)
    form.get_by_text("预览并执行", exact=True).click()
    assert form.get_by_text("运行工作流", exact=True).is_disabled()
    assert not any(p.endswith("/regressions/perf/execute") for p in requested)
    form.locator(".wf-box input[type=checkbox]").last.check()
    form.get_by_text("运行工作流", exact=True).click()
    form.locator(".wf-result").filter(has_text="trial").wait_for()
    home.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
    home.locator(".dc-tabs").wait_for()
    home.locator(".dc-header select").select_option("local")
    home.locator(".dc-tabs").get_by_text("可用驱动",exact=True).click()
    assert "Node.js" not in home.locator(".dc-list").inner_text()
    assert home.locator(".dc-manage").first.is_disabled()
    assert all(item in home.locator(".dc-list").inner_text() for item in ("k6","Playwright"))
    assert not home.get_by_text("工作流能力",exact=True).count()
    assert not home.get_by_text("停用工作流节点",exact=True).count()
    home.locator(".os-rail").get_by_text("新建测试", exact=True).click()
    form.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
    form.locator(".wf-result").filter(has_text="BLOCK").wait_for(timeout=20000)
    assert form.locator(".wf-result").count() == 2
    assert sum(p.endswith("/regressions/perf/execute") for p in requested) == 1
    if os.getenv("TESTOS_PREVIOUS_UI"):
        from check_previous import verify_previous

        current_build = build
        try:
            build = Path(os.environ["TESTOS_PREVIOUS_UI"]).resolve() / "apps/web/.next"
            verify_previous(home, desktop=False)
        finally:
            build = current_build
        home.reload()
        home.locator(".px-switch").wait_for()
        form.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
        form.locator(".wf-result").filter(has_text="BLOCK").first.wait_for()
        assert sum(p.endswith("/regressions/perf/execute") for p in requested) == 1
    print("Approved team regression adapter with fixture API OK", flush=True)
    workflow_fixture = False
    for path, title in (
        ("workspaces", "项目"), ("ai-tests", "测试任务"), ("execution", "执行中心"),
        ("test-design", "测试资产"), ("issues", "问题中心"), ("runs", "测试报告"),
    ):
        home.goto("https://testos.invalid/"+path)
        panel=home.locator(".pc.px-board")
        panel.locator(".pc-head h1").filter(has_text=title).wait_for()
        assert panel.locator("h1").count()==1
        assert not panel.locator(".px-tabs").count()
        for width,theme in ((w,t) for w in (768,960,1366,1920) for t in ("light","dark")):
            home.set_viewport_size(dict(width=width,height=720))
            home.locator(".os-theme select").select_option(theme,force=True)
            home.locator(f'html[data-theme="{theme}"]').wait_for()
            assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            assert home.locator(".os-main").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            if (width,theme) in ((960,"light"),(1366,"dark")):
                home.screenshot(path=f"work/center-web-{path}-{theme}.png",animations="disabled")
    home.set_viewport_size(dict(width=1280,height=800))
    home.goto("https://testos.invalid/workspaces")
    board=home.locator(".px-board")
    assert home.evaluate("""() => {
        const key=Object.keys(localStorage).find(k=>k.endsWith(".proofs"))
        const rows=JSON.parse(localStorage.getItem(key))
        return rows.length>0 && rows.every(r=>r.owner.id==="project" && r.taskName)
    }""")
    home.locator(".px-switch").click()
    home.locator(".px-menu button").filter(has_text="Trial").first.click()
    home.wait_for_url("**/workspaces")
    board.locator(".px-trend").wait_for()
    home.screenshot(path="work/portfolio-web.png",animations="disabled")
    board.locator(".px-trend button").first.click()
    board.locator(".px-proof").first.wait_for()
    assert "BLOCK" in board.inner_text()
    board.get_by_text("共享运行摘要",exact=True).click()
    home.locator(".os-decision[open] .decision-accept").click()
    board.get_by_text("已共享运行摘要",exact=True).wait_for()
    board.get_by_text("查看关联问题",exact=True).click()
    board.locator(".pc-problem").first.click()
    board.locator(".px-issue").first.wait_for()
    home.keyboard.press("Escape")
    home.locator(".px-switch").click()
    home.locator(".px-menu").get_by_text("全部项目",exact=True).click()
    board.locator(".pc-head h1").filter(has_text="问题中心").first.wait_for()
    home.locator(".os-rail").get_by_text("首页",exact=True).click()
    home.locator(".os-intent-composer").wait_for()
    print("Web project assignment, overview, run, issue and consented metadata-only share OK")
    home.goto("https://testos.invalid/regressions")
    desktop.locator(".os-rail").get_by_text("测试报告", exact=True).click()
    desktop.locator(".px-switch").click()
    desktop.locator(".px-menu").get_by_text("全部项目",exact=True).click()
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
    desktop.locator(".pc-unowned > summary").click()
    desktop.locator(".pc-external .pc-ident").first.click()
    compare("checks", [".ws-check-list button", ".ws-failure-banner", ".ws-toolbar", ".ws-tabs"])
    home.locator(".ev-media .ws-empty").get_by_text("尚未采集到截图").wait_for()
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
    compare("report", [
        ".ws-report-fields", ".ws-verdict", ".ws-section-head", ".ds-intro", ".ds-bar"
    ])
    for client in (home, desktop):
        assert client.locator("article.ds > section").count()==8
        for width in (960,1366,1920):
            client.set_viewport_size(dict(width=width,height=800))
            assert client.locator(".ds").evaluate(
                "e=>e.clientWidth>280 && e.scrollWidth<=e.clientWidth+1"
            )
        client.set_viewport_size(dict(width=1280,height=800))
    home.locator(".agent-toggle").click()
    agent = home.locator(".agent-panel")
    agent.locator(".agent-local").click()
    agent.locator("textarea").fill("Explain this report")
    agent.get_by_label("附上页面摘要").check()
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
