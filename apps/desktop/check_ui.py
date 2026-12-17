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
    operations: list[str] = []
    replay = "--replay-plan" in sys.argv and bool({"--site-only", "--review-only"} & set(sys.argv))

    def send(req: dict[str, Any]) -> Any:
        operations.append(req["op"])
        if replay and req.get("action") in ("flow_provider", "flow_plan"):
            if req["action"] == "flow_provider":
                return {"name": "Offline parameter replay", "digest": "local-only"}
            assert req["approved"] == "local-only"
            kind = "ui" if "--site-only" in sys.argv else "suite"
            draft = json.loads(Path(f"work/mission-live-{kind}.json").read_text())
            assert draft["steps"] == [kind]
            return dict(**draft, reason="Recorded parameters", gaps=[])
        if "--site-only" in sys.argv:
            assert req["op"] not in ("pick", "inspect", "advice"), req["op"]
        if req["op"] == "pick":
            if "--no-suite-only" in sys.argv:
                return str(trial)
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
        if "--intent-only" in sys.argv and req.get("action") == "flow_provider":
            raise ValueError("No local model configured")
        if "--no-suite-only" in sys.argv and req["op"] == "workflow_check" and "error" in payload:
            raise ValueError(payload["error"])
        assert "data" in payload, payload
        return payload["data"]

    if "--site-only" not in sys.argv:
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
    if "--portfolio-only" in sys.argv:
        page.evaluate("""() => {
          const uid=()=>crypto.randomUUID(), dt=(n=0)=>new Date(Date.now()-n*3600000).toISOString()
          const projects=["订单管理系统","支付服务","移动端商城","仓储与配送","会员服务"]
            .map((name,i)=>({
            name,id:uid(),workspace:"local",targets:[{id:uid(),kind:"web",
              value:"http://localhost:900"+i+"/",environment:"QA",name:name+" · QA"}]
          }))
          const runs=[],vs=[]
          projects.forEach((owner,i)=>{
            for(let j=0;j<(i===0?4:i===4?0:2);j++){
              const taskId=uid(),name=owner.name+" · "+
                ["核心流程验收","订单详情布局","登录与搜索","退款回归"][j]
              const nodes=[]
              for(const kind of (j===0?["suite","ui","assertion","report"]:["ui","report"])){
                nodes.push({id:uid(),after:nodes.length?[nodes.at(-1).id]:[],kind,x:nodes.length*320,y:0,
                  url:kind==="ui"?owner.targets[0].value:"",ref:"",mobile:false,dark:false,sample:false})
              }
              for(let k=0;k<2;k++)vs.push({owner,name,id:uid(),taskId,nodes,date:dt(i+j+k+24)})
              for(let k=0;k<4;k++){
                const h=i*8+j*2+k*6+.5,time=dt(h),items={},labels={}
                const bad=(i+j+k)%3===0,stale=i===0&&j===1&&!k, skip=j===2&&!k
                for(const n of nodes){
                  labels[n.id]=n.kind
                  const blocked=bad&&n.kind==="ui"
                  items[n.id]={state:stale?"running":skip?"skipped":blocked?"blocked":"done",observedAt:dt(h-.01),
                    note:stale?"":skip?"SKIPPED":blocked?"订单详情 · 等待页面加载超时":"已完成",
                    business:n.kind==="report"||skip||stale?undefined:blocked?"BLOCK":"PASS"}
                }
                runs.push({owner,time,finished:stale?undefined:dt(h-.02),taskName:name,taskId,id:uid(),items,labels,plan:nodes,
                  summary:taskId,digest:uid(),build:"v2.4."+ (5-k)})
              }
            }
          })
          localStorage.setItem("testos.project-index.1.desktop",JSON.stringify({version:1,assigned:{},reviewed:{},projects}))
          localStorage.setItem("desktop:local.flows",JSON.stringify(vs))
          localStorage.setItem("desktop:local.proofs",JSON.stringify(runs))
          dispatchEvent(new Event("testos.workflow.changed"))
        }""")
        rail=page.locator(".os-rail")
        board=page.locator(".pc.px-board")
        def navigate(name: str) -> None:
            rail.get_by_text(name,exact=True).click()
            board.locator(".pc-head h1").filter(has_text=name).wait_for()
            page.locator(".os-main").evaluate("el=>el.scrollTop=0")
        for center, name in zip(
            ("spaces", "ai", "execution", "assets", "issues", "evidence"),
            ("项目", "测试任务", "执行中心", "测试资产", "问题中心", "测试报告"),
            strict=True,
        ):
            navigate(name)
            for width in (960,1366):
                page.set_viewport_size(dict(width=width,height=816 if width>1000 else 570))
                for theme in ("light","dark"):
                    page.locator(".os-theme select").select_option(theme,force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert board.locator("h1").count()==1
                    assert not board.locator(".px-tabs").count()
                    assert board.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),(name,width)
                    assert page.locator(".os-main").evaluate(
                        "e=>e.scrollWidth<=e.clientWidth+1"
                    ), name
                    if width>1000 and theme=="dark":
                        page.screenshot(path=f"work/center-{center}.png",animations="disabled")
            if center=="spaces":
                assert board.locator(".pc-project").count()==5
                board.locator(".pc-seg button").last.click()
                board.locator(".pc-grid.list").wait_for()
                board.locator(".pc-seg button").first.click()
            if center=="ai":
                group=board.locator(".pc-group").first
                assert group.locator(".pc-task:not(.pc-label)").count()==4
                assert group.locator(".pc-label").evaluate(
                    "e=>getComputedStyle(e).display==='grid' && "
                    "e.children[1].offsetLeft>e.children[0].offsetLeft+100"
                )
                group.locator(".pc-collapse").click()
                navigate("项目")
                navigate(name)
                assert group.locator(".pc-line").count()==0
                group.locator(".pc-collapse").click()
                group.locator(".pc-line .pc-icon").last.click()
                board.locator(".pc-drawer").wait_for()
                page.keyboard.press("Escape")
            if center=="execution":
                assert board.locator('.pc-badge[data-tone="unknown"]').count()==1
                board.locator(".pc-run .pc-link").first.click()
                board.locator(".pc-console").wait_for()
                board.locator(".pc-detail header .pc-icon").first.click()
                board.locator(".pc-full").wait_for()
                assert "执行中" not in board.locator(".pc-full").inner_text()
                page.screenshot(path="work/center-monitor.png",animations="disabled")
                board.locator(".pc-detail header .pc-icon").first.click()
            if center=="issues":
                board.locator(".pc-problem").first.click()
                board.locator(".px-issue").first.wait_for()
                board.locator(".pc-drawer .pc-note select").first.select_option("P1")
                assert board.locator(".pc-rank").first.inner_text()=="P1"
                page.screenshot(path="work/center-drawer.png",animations="disabled")
                page.keyboard.press("Escape")
            if center=="evidence":
                assert not board.locator('.pc-badge[data-tone="unknown"]').count()
                board.locator(".pc-head button").first.click()
                assert board.locator(".pc-drawer .pc-ring").count()==2
                page.keyboard.press("Escape")
                page.locator(".px-switch").click()
                page.locator(".px-menu button").filter(has_text="订单管理系统").first.click()
                board.locator(".pc-single").wait_for()
                assert "支付服务" not in board.inner_text()
                board.locator(".pc-report .pc-ident").first.click()
                board.locator(".px-proof").first.wait_for()
                assert board.get_by_text("返回列表",exact=True).count()==1
                page.screenshot(path="work/center-report.png",animations="disabled")
                page.emulate_media(media="print")
                assert board.locator(".pc-detail").is_visible()
                assert not rail.is_visible()
        page.emulate_media(media="screen")
        page.locator(".os-language select").select_option("en-US",force=True)
        assert not any("\u4e00"<=c<="\u9fff" for c in board.locator(".pc-head").inner_text())
        page.screenshot(path="work/center-en.png",animations="disabled")
        assert "suite" not in operations
        print("Project views, queries, drawers, grouping, comparison and print OK")
        sys.exit(0)
    if "--projects-only" in sys.argv:
        page.set_default_timeout(12000)
        rail = page.locator(".os-rail")
        board = page.locator(".px-board")

        def nav(label: str) -> None:
            rail.get_by_text(label, exact=True).click()

        def make_project(name: str) -> str:
            page.locator(".px-switch").click()
            page.locator(".px-menu").get_by_text("新建项目",exact=True).click()
            page.locator(".px-dialog input").fill(name)
            click("创建项目")
            board.locator(".px-form").wait_for()
            key = page.evaluate("sessionStorage.getItem('testos.project-index.1.desktop.selected')")
            assert isinstance(key, str) and key
            return key

        def logs() -> list[dict[str, Any]]:
            items = page.evaluate("JSON.parse(localStorage.getItem('desktop:local.proofs')||'[]')")
            assert isinstance(items, list)
            return items

        first_id=make_project("ERP")
        project_form=board.locator(".px-form")
        project_form.locator("select").select_option("folder")
        project_form.locator("input").first.fill("Checkout")
        click("选择工程目录")
        click("添加测试对象")
        board.locator(".px-row").get_by_text("新建测试",exact=True).click()
        page.get_by_text("审查并运行固定测试", exact=True).wait_for(timeout=25000)
        page.locator(".wf-actions input").first.fill("Payment review")
        click("保存新版本")
        click("审查并运行固定测试")
        assert "ERP" in page.locator(".wf-review").inner_text()
        page.locator(".wf-review input").check()
        # Hold the actual suite invocation until after a project change.
        page.evaluate("""() => {
          const invoke=window.send;
          window.send=req=>req.op==="suite"?new Promise(resolve=>{
            window.resumeTest=()=>resolve(invoke(req))
          }):invoke(req)
        }""")
        click("运行工作流")
        page.wait_for_function("!!window.resumeTest")
        page.locator(".px-switch").click()
        page.once("dialog",lambda d:d.accept())
        page.locator(".px-menu").get_by_text("全部项目",exact=True).click()
        assert not page.evaluate(
            "sessionStorage.getItem('testos.project-index.1.desktop.selected')"
        )
        page.evaluate("window.resumeTest()")
        page.wait_for_function("""JSON.parse(localStorage.getItem('desktop:local.proofs'))[0]
            .items && Object.values(
              JSON.parse(localStorage.getItem('desktop:local.proofs'))[0].items)
              .some(item=>item.business==="BLOCK")""",timeout=45000)
        page.locator(".px-switch").click()
        page.locator(".px-menu button").filter(has_text=first_id[:8]).click()
        assert logs()[0]["owner"]["id"]==first_id
        assert logs()[0]["owner"]["targets"][0]["name"]=="Checkout"
        nav("首页")
        board.locator(".px-trend").wait_for()
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel .agent-local").click()
        data=page.locator(".agent-panel .agent-data")
        data.get_by_text("Open findings 1",exact=False).first.wait_for()
        assert "project-example" not in data.inner_text()
        page.locator(".agent-toggle").click()
        page.locator(".os-theme select").select_option("dark",force=True)
        for width in (960,1366):
            page.set_viewport_size(dict(width=width,height=800))
            assert page.locator(".os-topbar").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            assert board.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            page.screenshot(path=f"work/portfolio-{width}.png",animations="disabled")
        nav("执行中心")
        board.locator(".pc-run").first.wait_for()
        assert not board.locator(".pc-external").count()
        nav("问题中心")
        board.locator(".pc-problem").first.click()
        board.locator(".px-issue").first.wait_for()
        board.locator(".px-issue button").first.click()
        board.locator(".px-proof").first.wait_for()
        assert "Payment review" in board.inner_text()
        page.screenshot(path="work/portfolio-trace.png",animations="disabled")
        click("载入原计划复测")
        page.locator(".wf-node").first.wait_for()
        page.get_by_text("审查并运行固定测试",exact=True).wait_for(timeout=25000)
        assert operations.count("suite")==1
        assert not page.locator(".wf-review input").count()
        nav("项目")
        board.locator(".pc-project .pc-icon").first.click()
        page.once("dialog",lambda d:d.accept("ERP v2"))
        click("重命名")
        board.get_by_role("heading",name="ERP v2",exact=True).wait_for()
        page.keyboard.press("Escape")
        second=make_project("ERP v2")
        assert second!=first_id
        page.keyboard.press("Escape")
        nav("测试报告")
        board.get_by_text("暂无工作流记录").wait_for()
        assert "Payment review" not in board.inner_text()
        page.locator(".px-switch").click()
        page.locator(".px-menu button").filter(has_text=first_id[:8]).click()
        nav("测试任务")
        board.get_by_text("Payment review",exact=True).first.wait_for()
        page.reload()
        page.locator(".px-switch").filter(has_text="ERP v2").wait_for()
        nav("测试报告")
        board.get_by_text("Payment review",exact=True).click()
        assert logs()[0]["owner"]["name"]=="ERP"
        nav("项目")
        board.locator(".pc-project .pc-icon").first.click()
        page.once("dialog",lambda d:d.accept())
        click("归档项目")
        archived = board.locator(".pc-project").filter(has_text=first_id[:8])
        archived.get_by_text("已归档", exact=False).first.wait_for()
        archived.locator(".pc-icon").click()
        click("恢复项目")
        page.keyboard.press("Escape")
        nav("测试报告")
        board.get_by_text("Payment review",exact=True).wait_for()
        print("Project identity, traceability, reload, rename and archive OK")
        browser.close()
        sys.exit(0)
    if "--no-suite-only" in sys.argv:
        import hashlib

        custom = os.getenv("TESTOS_REVIEW_TRIAL")
        trial = Path(custom).resolve() if custom else Path(temp) / "NoSuite"
        if not custom:
            trial.mkdir()
            (trial / "checkout.py").write_text("def eligible(value):\n    return value >= 10000\n")
            (trial / "README.md").write_text("Value must be greater than 10000.")
            private = trial / ".git" / "testos-agent"
            private.mkdir(parents=True)
            rule = dict(
                criterion="Must be greater than 10000",
                function="eligible",
                comparison=">",
                threshold=10000,
                examples=[9999, 10000, 10001],
            )
            (private / "acceptance.json").write_text(json.dumps(rule))
            (private / "policy.json").write_text(
                json.dumps(dict(source="checkout.py", root=str(trial), rule=rule))
            )

        def snapshot() -> list[str]:
            return [
                hashlib.sha256((trial / name).read_bytes()).hexdigest()
                for name in (
                    "checkout.py",
                    "README.md",
                    ".git/testos-agent/policy.json",
                    ".git/testos-agent/acceptance.json",
                )
            ]

        before = snapshot()
        page.set_default_timeout(25000)
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="代码测试").click()
        click("预览并执行")
        audit = page.locator(".flow-audit")
        audit.locator('[data-code="NO_PROJECT"]').click()
        card = page.locator(".wf-node[data-kind=suite]")
        panel = page.locator(".flow-inspector")
        panel.locator(".project-path").wait_for()
        assert str(trial) in (card.locator(".wf-body").get_attribute("title") or "")
        assert trial.name in card.inner_text() and "缺少测试" in card.inner_text()
        click("预览并执行")
        assert audit.locator('[data-code="NO_EXECUTABLE_TESTS"]').count() == 1
        assert not page.locator(".wf-review input").count()
        assert "01 · 代码测试" in audit.inner_text(), audit.inner_text()
        page.mouse.move(50, 50)
        page.screenshot(path="work/project-gap.png", animations="disabled")
        page.locator(".os-theme select").select_option("dark", force=True)
        page.locator('html[data-theme="dark"]').wait_for()
        page.screenshot(path="work/project-gap-dark.png", animations="disabled")
        audit.get_by_text("核对独立规则", exact=False).first.click()
        assert operations.count("pick") == 1
        panel.get_by_text("采用规则并生成边界检查", exact=True).click()
        panel.get_by_text("预览检查范围", exact=True).wait_for()
        assert "独立规则" in card.inner_text()
        click("预览检查范围")
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        assert "10000" in page.locator(".wf-review").inner_text()
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").first.filter(has_text="10000").wait_for()
        result = page.locator(".wf-result").first.inner_text()
        assert "BLOCK" in result and "预期 false" in result and "实际 true" in result, result
        assert before == snapshot()
        page.screenshot(path="work/project-counterexample.png", animations="disabled")
        page.locator(".flow-log header button").click()
        panel.get_by_text("仅检查语法", exact=True).click()
        panel.locator(".project-selection").filter(has_text="仅检查语法").wait_for()
        click("预览并执行")
        assert not page.locator(".wf-review input").is_checked()
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").first.filter(has_text="CHECKED").wait_for()
        assert "PASS" not in page.locator(".wf-result").first.inner_text()
        page.locator(".flow-log header button").click()
        panel.get_by_text("根据需求补充边界样本", exact=True).click()
        panel.get_by_label("脱敏需求").fill("Value must be greater than 10000.")
        for index, expected in enumerate(("false", "false", "true")):
            panel.locator(".project-probe select").nth(index).select_option(expected)
        panel.get_by_text("核对并采用样本", exact=True).click()
        panel.locator(".project-selection").filter(has_text="补充样本").wait_for()
        click("预览并执行")
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").first.filter(has_text="10000").wait_for()
        assert "BLOCK" in page.locator(".wf-result").first.inner_text()
        assert before == snapshot() and operations.count("pick") == 1
        if not custom:
            from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
            from threading import Thread

            calls: list[dict[str, Any]] = []

            class FakeProvider(BaseHTTPRequestHandler):
                def do_POST(self) -> None:
                    body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    calls.append(json.loads(body["messages"][-1]["content"]))
                    text = json.dumps(
                        {
                            "cases": [
                                {"args": [10000], "expected": False, "basis": "greater than 10000"}
                            ]
                        }
                    )
                    data = json.dumps(
                        {"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            with ThreadingHTTPServer(("127.0.0.1", 0), FakeProvider) as server:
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
                    page.locator(".flow-log header button").click()
                    panel.get_by_text("预览 AI 补测请求", exact=True).click()
                    confirm = panel.get_by_text("确认调用模型", exact=True)
                    confirm.wait_for()
                    assert calls == []
                    confirm.click()
                    panel.get_by_text("改为手动填写", exact=True).wait_for()
                    assert calls == [
                        dict(
                            requirement="Value must be greater than 10000.",
                            probes=[9999, 10000, 10001],
                        )
                    ]
                    panel.get_by_text("核对并采用样本", exact=True).click()
                    panel.locator(".project-selection").filter(
                        has_text="10000 → false · greater than 10000"
                    ).wait_for()
                    assert not page.locator(".wf-review").count()
                    print("Isolated provider preview, outbound payload and draft adoption OK")
                finally:
                    server.shutdown()
            click("预览并执行")
            assert not page.locator(".wf-review input").is_checked()
            page.locator(".wf-review input").check()
            (trial / "example.py").write_text(
                'def twice(x):\n    """Return twice the input.\n'
                '    >>> twice(3)\n    6\n    """\n    return x + 1\n'
            )
            click("运行工作流")
            page.locator(".wf-result[data-state=blocked]").wait_for()
            page.get_by_text("项目已变化，请重新扫描",exact=False).first.wait_for()
            page.locator(".flow-log header button").click()
            panel.get_by_text("重新扫描",exact=True).click()
            panel.get_by_text("回放文档示例",exact=True).click()
            click("预览检查范围")
            assert not page.locator(".wf-review input").is_checked()
            assert "example.py" in page.locator(".wf-review").inner_text()
            page.locator(".wf-review input").check()
            click("运行工作流")
            page.locator(".wf-result").first.filter(has_text="BLOCK").wait_for()
            assert operations.count("examples")==1
            print("Stale plan blocked, rescan and documented counterexample OK")
        print(
            "Project without test files: selected once, independent counterexample "
            "10000 expected false actual true, syntax only, manual examples, source unchanged"
        )
        browser.close()
        sys.exit(0)
    if "--drivers-only" in sys.argv:
        import hashlib
        import shutil

        source = Path(os.environ["K6_BIN"])
        pin = "6b68dbae8de12ae761da8722f1a182ee3ff47fe68e829b89e74a2796ded83fcb"
        assert hashlib.sha256(source.read_bytes()).hexdigest() == pin
        offline = Path(temp) / "catalog"
        managed = Path(temp) / "managed"
        (offline / "2.4.0").mkdir(parents=True)
        shutil.copyfile(source, offline / "2.4.0" / "k6.exe")
        (offline / "catalog.json").write_text(json.dumps({"2.4.0": pin}))
        os.environ.update(
            TESTOS_K6_CATALOG=str(offline / "catalog.json"), TESTOS_K6_HOME=str(managed)
        )
        os.environ.pop("K6_BIN", None)
        page.set_default_timeout(30000)
        page.locator(".os-theme select").select_option("dark")
        page.locator(".os-rail").get_by_text("驱动中心",exact=True).click()
        pw_row = page.locator("[data-engine=playwright]")
        k6_row = page.locator("[data-engine=k6]")
        pw_row.get_by_text("自检", exact=True).click()
        pw_row.get_by_text("就绪", exact=True).wait_for()
        click("安装驱动")
        k6_row.locator(".dc-manage").click()
        page.locator("#driver-tab-versions").click()
        page.once("dialog", lambda d: d.dismiss())
        click("安装并启用")
        assert not (managed / "2.4.0").exists()
        page.on("dialog", lambda d: d.accept())
        click("安装并启用")
        page.get_by_text("已启用托管版本",exact=False).wait_for()
        assert (managed / "2.4.0" / "k6.exe").is_file()
        page.keyboard.press("Escape")
        page.locator(".dc-tabs button").first.click()
        k6_row.get_by_text("文件已校验",exact=True).wait_for()
        assert page.locator(".dc-row").count() == 2
        page.screenshot(path="work/driver-center-local.png", animations="disabled")
        pw_row.locator(".dc-manage").click()
        page.locator(".dc-facts").wait_for()
        assert "Chromium" in page.locator(".driver-detail-content").inner_text()
        page.screenshot(path="work/driver-center-drawer.png",animations="disabled")
        page.keyboard.press("Escape")
        k6_row.locator(".dc-manage").click()
        page.locator("#driver-tab-versions").click()
        click("停用")
        click("卸载")
        page.get_by_text("安装并启用",exact=True).wait_for()
        assert not (managed / "2.4.0").exists() and source.is_file()
        print("Real browser check, cancel, offline k6 install, checksum, deactivate and remove OK")
        sys.exit(0)

    if "--intent-only" in sys.argv:
        goals = [
            "网站测试",
            "代码审查",
            "检查一下",
            "帮我验收",
            "压测一下",
            "看一下这个页面布局",
            "移动端和桌面端",
            "inspect this repository",
            "review the checkout",
            "pytest",
            "先跑代码再检查网页",
            "找重复下单的问题",
            "不要执行，只审查",
            "硬件在环",
            "验证库存",
            "启动浏览器并提交表单",
            "切换暗色看下",
            "直接发布到生产",
            "删除所有证据",
            "?",
        ]
        for goal in goals:
            operations.clear()
            page.locator(".os-intent-composer textarea").fill(goal)
            page.locator(".os-intent-composer button").click()
            page.locator(".mission").wait_for()
            assert page.locator(".mission textarea").first.input_value() == goal
            assert not page.locator(".ui-studio,.wf-result,.wf-review").count()
            assert not set(operations).intersection(
                {"pick", "inspect", "suite", "ui_tour", "workspace_ask"}
            )
            page.locator(".os-brand").first.click()
            page.locator(".os-intent-composer").wait_for()
        page.locator(".os-intent-composer textarea").fill("代码审查")
        page.locator(".os-intent-composer button").click()
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel textarea").fill("只看语法")
        page.locator(".agent-plan").click()
        page.wait_for_function(
            """()=>document.querySelector('.mission textarea')?.value.includes('只看语法')"""
        )
        assert "代码审查" in page.locator(".mission textarea").input_value()
        click("请 AI 起草计划")
        page.locator(".manual-steps").wait_for()
        assert not page.locator(".wf-result,.wf-review").count()
        print("20 goals, follow-up and no-model fallback OK")
        sys.exit(0)
    if "--evidence-only" in sys.argv or "--site-only" in sys.argv:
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

        if "--site-only" in sys.argv:
            with ThreadingHTTPServer(("127.0.0.1", 0), Site) as fixture:
                Thread(target=fixture.serve_forever, daemon=True).start()
                try:
                    goal = (
                        "帮我全面测试这个网站，检查页面布局、按钮交互、"
                        "表单提交、业务流程以及可能存在的问题。"
                    )
                    page.locator(".os-intent-composer textarea").fill(goal)
                    page.locator(".os-intent-composer button").click()
                    page.locator(".mission").wait_for()
                    assert not page.locator(".ui-studio").count()
                    if replay:
                        page.once("dialog", lambda dialog: dialog.accept())
                        click("请 AI 起草计划")
                        click("采用草案")
                        assert page.locator(".flow-inspector").get_by_label(
                            "追加窄屏", exact=True
                        ).is_checked()
                    else:
                        click("检查网站")
                    page.locator(".flow-inspector input[type=url]").wait_for()
                    assert not seen
                    click("详细巡检工具")
                    click("打开详细巡检")
                    studio = page.locator(".ui-studio")
                    entry = studio.locator("input[type=url]")
                    entry.wait_for()
                    assert not entry.input_value() and goal in studio.inner_text()
                    consent = studio.locator(".uit-consent input")
                    entry.fill("https://example.invalid/")
                    assert consent.is_disabled()
                    entry.fill(f"http://127.0.0.1:{fixture.server_port}/")
                    assert studio.locator(".button-primary").first.is_disabled()
                    assert not seen
                    consent.check()
                    click("开始探索与检查")
                    report = studio.locator(".uit-report")
                    report.wait_for(timeout=45000)
                    assert "/" in seen and "/orders" not in seen
                    choices = studio.locator(".uit-choices")
                    choices.get_by_text("/orders", exact=True).click()
                    choices.get_by_text("filters", exact=False).click()
                    assert not consent.is_checked()
                    consent.check()
                    click("按当前范围复测")
                    studio.locator("fieldset:not([disabled])").first.wait_for(timeout=45000)
                    assert "/orders" in seen and report.is_visible(), studio.inner_text()[:800]
                    page.get_by_text("查看巡检截图", exact=True).first.click()
                    report.locator("img").first.wait_for(timeout=15000)
                    page.screenshot(path="work/site-journey.png")
                    print("Home to inspection, scoped retest and evidence OK")
                finally:
                    fixture.shutdown()
            browser.close()
            sys.exit(0)
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="UI 自动巡检").click()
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
                inspector=page.locator(".flow-inspector")
                inspector.get_by_text("执行记录",exact=True).click()
                assert "PASS" in inspector.inner_text() and "SHA-256" in inspector.inner_text()
                inspector.get_by_text("配置",exact=True).click()
                minimum.fill("2")
                execute_assertion("FAIL")
            finally:
                server.shutdown()
        page.locator(".flow-log header button").click()
        page.locator(".wf-node").first.locator(".wf-body").click()
        page.locator(".flow-inspector input[type=url]").fill("http://127.0.0.1:1/")
        assert not page.locator(".flow-candidates input:checked").count()
        execute_assertion("INCONCLUSIVE")
        page.locator(".os-rail").get_by_text("测试报告",exact=True).click()
        page.locator(".pc-summary .pc-ident").first.click()
        page.locator(".px-proof .pc-images button").first.click()
        page.locator(".pc-images img").first.wait_for()
        assert page.locator(".pc-images img").first.evaluate(
            "async e=>{await e.decode();return e.naturalWidth>0}"
        )
        print("Discovery, consent, assertions, missing data and original screenshot OK")
        sys.exit(0)

    if "--migration-only" in sys.argv:
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        click("自定义工作流")
        page.get_by_label("工作流属性",exact=True).click()
        page.locator(".flow-inspector summary").filter(has_text="任务目标").click()
        page.locator(".flow-inspector").get_by_label("需求编号",exact=True).fill("REQ-1024")
        click("保存新版本")
        click("返回测试方式")
        key = page.evaluate("""() => {
            const scope=Object.keys(localStorage).find(k=>k.endsWith(".flows")).slice(0,-6)
            const version = JSON.parse(localStorage.getItem(scope+".flows"))[0]
            if(!version.taskId || version.goalRef!=="REQ-1024") throw Error("missing linkage")
            delete version.taskId
            delete version.goalRef
            localStorage.setItem(scope+".flows", JSON.stringify([version]))
            localStorage.setItem(scope+".proofs",JSON.stringify([{
              id:"old-failure",digest:"original",time:new Date().toISOString(),
                labels:{old:"ui"},items:{old:{state:"blocked",note:"ORIGINAL FAIL"}}}]))
            localStorage.setItem(scope+".disabled.ui","1")
            localStorage.setItem(scope+".disabled.suite","1")
            return scope+".disabled."
        }""")
        page.reload()
        page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
        page.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
        assert "ORIGINAL FAIL" in page.locator(".wf-result").first.inner_text()
        page.locator(".wf-row").first.click()
        click("预览并执行")
        assert "旧版已停用" in page.locator(".wf-review").inner_text()
        assert not page.locator(".wf-review input").count()
        page.locator(".wf-review header button").click()
        for yes in (False,True):
            page.once("dialog", (lambda d: d.accept()) if yes else (lambda d: d.dismiss()))
            click("确认迁移")
            assert page.evaluate("k=>localStorage.getItem(k+'ui')",key) == (None if yes else "1")
            assert page.evaluate("k=>localStorage.getItem(k+'suite')",key) == "1"
        click("离线故障样例")
        click("预览并执行")
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        assert not page.locator(".wf-result").count()
        print("Legacy stop, cancel, isolated migration and fresh approval OK")
        sys.exit(0)

    if "--review-only" in sys.argv:
        page.locator(".os-intent-composer textarea").fill("代码审查")
        page.locator(".os-intent-composer button").click()
        page.locator(".mission").wait_for()
        assert not page.locator(".mission .wf-box").count()
        if replay:
            page.once("dialog", lambda dialog: dialog.accept())
            click("请 AI 起草计划")
            page.get_by_text("Recorded parameters", exact=True).wait_for()
            click("采用草案")
        else:
            page.locator(".mission-tools").get_by_role("button",name="代码审查",exact=True).click()
        assert "pick" not in operations
        page.locator(".flow-inspector").get_by_text("选择项目并审查",exact=True).click()
        page.get_by_text("审查并运行固定测试", exact=True).wait_for(timeout=25000)
        assert "project-example" in page.locator(".flow-inspector").inner_text()
        assert not page.locator(".wf-result").count()
        click("步骤")
        assert "project-example" in page.locator(".flow-list").inner_text()
        assert page.locator(".flow-list .wf-row").count() == 2
        click("画布")
        assert page.locator(".wf-node").count() == 2
        page.screenshot(path="work/agent-project-review.png")
        click("保存新版本")
        click("审查并运行固定测试")
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        page.locator(".wf-review input[type=checkbox]").check()
        click("运行工作流")
        page.locator(".test-start fieldset:not([disabled])").first.wait_for(timeout=60000)
        assert page.locator(".wf-result").count() == 2
        suite_result = page.locator(".wf-result").first
        trace = page.evaluate("""() => {
            const scope=Object.keys(localStorage).find(k=>k.endsWith(".flows")).slice(0,-6)
            const version=JSON.parse(localStorage.getItem(scope+".flows"))[0]
            const run=JSON.parse(localStorage.getItem(scope+".proofs"))[0]
            return [version.taskId===run.taskId,version.id===run.versionId,
                    version.suiteId===run.suiteId,run.summary.length]
        }""")
        assert trace == [True,True,True,64], trace
        assert suite_result.get_attribute("data-state") == "review"
        assert "BLOCK" in suite_result.inner_text() and '"BLOCK":1' in suite_result.inner_text()
        assert '"PASS":1' in suite_result.inner_text()
        click("返回测试方式")
        page.locator(".mission-results").get_by_text("BLOCK", exact=False).first.wait_for()
        assert str(folder) not in page.locator(".mission-results").inner_text()
        assert temp not in page.locator(".mission-results").inner_text()
        print("Review to pinned suite and session history OK")
        sys.exit(0)

    if "--planning-only" in sys.argv:

        def draft_goal(text: str) -> None:
            page.locator(".agent-toggle").click()
            page.locator(".agent-panel textarea").fill(text)
            page.locator(".agent-plan").click()
            if not page.locator(".wf-node").count():
                click("手动选择步骤")
                click("+ UI 自动巡检")
                click("+ 代码测试")
            else:
                page.locator(".flow-ai .manual-steps").wait_for()
                page.locator(".flow-ai").get_by_text("+ 性能测试", exact=True).click()
            page.get_by_text("采用草案", exact=True).wait_for()
            assert not page.locator(".wf-result,.wf-review").count()

        draft_goal("检查网站布局，再跑代码测试")
        click("采用草案")
        assert page.locator(".wf-node").count() == 3
        page.locator(".agent-toggle").click()
        click("检查当前工作流")
        review = page.locator(".wf-review")
        review.locator(".flow-audit").wait_for()
        assert review.locator(".flow-audit button").count() == 2, review.inner_text()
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
        review.locator("input").wait_for()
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
        review.locator(".flow-audit button").first.wait_for()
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
            rect = nodes.first.bounding_box()
            assert (
                rect and abs(rect["x"] - a["x"] - dx) < 2 and abs(rect["y"] - a["y"] - dy) < 2
            ), (a, rect, dx, dy)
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
        port_box = page.get_by_label("output 1", exact=True).bounding_box()
        dest = page.get_by_label("input 2", exact=True).bounding_box()
        assert port_box and dest
        sx, sy = port_box["x"] + 9, port_box["y"] + 9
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
        click("手动选择步骤")
        page.locator(".manual-steps").get_by_text("+ UI 自动巡检", exact=True).click()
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
        if page.locator(".pc-drawer").count():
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
        page.locator("[data-engine=playwright]").get_by_text("自检",exact=True).click(timeout=20000)
        page.locator("[data-engine=playwright] .dc-state").filter(
            has_text="就绪"
        ).wait_for(timeout=25000)
        page.screenshot(path="work/drivers-local-ready.png")
        click("安装驱动")
        page.locator("[data-engine=k6] .dc-manage").click()
        page.locator("#driver-tab-versions").click()
        if not os.getenv("TESTOS_K6_CATALOG"):
            page.get_by_text("TESTOS_K6_CATALOG", exact=False).wait_for()
        page.keyboard.press("Escape")
        page.locator(".os-rail").get_by_text("项目", exact=True).click()
        click("打开项目")
        page.get_by_text("回归计划", exact=False).first.wait_for(timeout=20000)
        page.keyboard.press("Escape")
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
        stopped = page.evaluate("""() => {
          const key=Object.keys(localStorage).find(k=>k.endsWith(".proofs"))
          const record=JSON.parse(localStorage.getItem(key))[0];
          return Object.fromEntries(record.plan.map(n=>[n.kind,record.items[n.id]]))
        }""")
        assert stopped["suite"].get("undispatched") and not stopped["suite"].get("id")
        assert not stopped["ui"].get("undispatched")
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
        click("详细巡检工具")
        click("打开详细巡检")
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
                        b"<body><h1>Local</h1></body></html>"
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
                page.locator(".dc-tabs").get_by_text("运行环境",exact=True).click()
                page.locator("[data-engine=node] .dc-manage").click(timeout=20000)
                page.locator("#driver-tab-versions").click()
                if not os.getenv("TESTOS_NODE_CATALOG"):
                    page.get_by_text("可从桌面包离线安装", exact=False).wait_for()
                    page.once("dialog", lambda dialog: dialog.accept())
                    click("安装并启用")
                    page.get_by_text("已启用托管版本", exact=False).wait_for()
                page.keyboard.press("Escape")
                page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
                click("自定义工作流")
                page.locator(".wf-layout input[type=url]").fill(
                    f"http://127.0.0.1:{server.server_port}/"
                )
                if resources:
                    page.on("dialog", lambda dialog: dialog.accept())
                    click("发现页面与控件")
                    choices=page.locator(".flow-candidates")
                    choices.locator("summary").filter(has_text="页面资源").click(timeout=40000)
                    asset=choices.get_by_label("/a.css",exact=True)
                    assert not asset.is_checked()
                    asset.check()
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
    page.locator(".pc-external .pc-ident").first.click()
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
    page.locator(".pc-drawer .suite-plan").wait_for(timeout=20000)
    page.keyboard.press("Escape")
    page.locator(".os-rail").get_by_text("测试资产", exact=True).click()
    page.locator(".pc-library nav").get_by_text("候选需求",exact=True).click()
    page.get_by_text("管理团队需求、用例与数据").wait_for()
    page.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
    page.get_by_text("团队驱动",exact=True).wait_for()
    inspect_ui()
    click("首页")
    click("订单重试回归")
    page.locator(".pc-drawer .suite-plan").wait_for(timeout=20000)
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
    assert page.locator(".mission textarea").first.input_value() == "threshold 10"
    page.locator(".os-rail").get_by_text("测试任务", exact=True).click()
    click("项目补测")
    page.locator(".pc-drawer textarea").first.wait_for()
    page.keyboard.press("Escape")
    click("首页")
    click("状态模型实验室")
    click("运行基准")
    page.get_by_text("正常对照误拦截次数").wait_for()
    click("首页")
    click("状态模型实验室")
    click("验证候选")
    page.get_by_text("完整报告").wait_for()
    page.locator(".os-rail").get_by_text("测试报告", exact=True).click()
    page.locator(".pc-external .pc-ident").first.click()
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
