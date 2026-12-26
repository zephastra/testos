import json
import os
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from typing import Any, Literal
from zipfile import ZIP_DEFLATED, ZipFile

import desk_samples
from playwright.sync_api import Locator, sync_playwright


def office_part(path: str, xml: str) -> bytes:
    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as doc:
        doc.writestr(path, xml)
    return buf.getvalue()


import_case = "--import-only" in sys.argv
if import_case:
    sys.argv.append("--typed-only")
folder = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
    samples = Path(temp)/"samples"
    desk_samples.create(samples,comparison=True)
    probe_pick = False
    operations: list[str] = []
    visual_calls: list[str] = []
    replay = "--replay-plan" in sys.argv and bool({"--site-only", "--review-only"} & set(sys.argv))

    def send(req: dict[str, Any]) -> Any:
        operations.append(req["op"])
        if "--sequence" in sys.argv and req.get("action") == "form_suggest":
            from testos_cli.form_suggest import AnonymousForm, proposal, suggest

            anonymous = AnonymousForm.model_validate(req["form"])
            assert set(req["form"]) == {"requirement", "minimum", "maximum", "controls"}
            assert (anonymous.minimum, anonymous.maximum) == (1, 9)
            pin = suggest(anonymous, dict(model="offline", url="https://example.invalid"))
            if not req.get("approved"):
                return pin
            assert req["approved"] == pin["digest"]
            # Deliberately offline. Test the UI's reply handling without sending any data.
            goal = anonymous.requirement
            assert goal in ("Add one", "Count records", "Sum values")
            metric = {"Add one": "unknown", "Count records": "count", "Sum values": "sum"}[goal]
            return proposal(anonymous, json.dumps(dict(
                actions=[dict(operation="create",slot=1,value=7)],
                expectation=metric, question="Which measure?" if metric=="unknown" else "",
            )))
        if "--guided-only" in sys.argv:
            if req["op"] == "models":
                return dict(active="g", items=[dict(id="g", model="Guided", hasKey=True)])
            if req.get("action") == "driver_check":
                visual_calls.append("browser")
                return dict(ok=visual_calls.count("browser") == 2, version="fixture")
            if req.get("action") in ("flow_provider", "flow_plan"):
                assert not any(key in json.dumps(req) for key in (
                    "127.0.0.1", "public test must pass", "fixture.txt", "project-example",
                ))
                if req["action"] == "flow_provider":
                    return dict(name="local", digest="fixture")
                assert req["approved"] == "fixture"
                visual_calls.append("model")
                turn = visual_calls.count("model")
                if turn == 1:
                    return dict(steps=["ui"], reason="Draft A", questions=["What views?"], gaps=[])
                if turn == 2:
                    assert req["prompt"] == "Layout\nmobile"
                    return dict(steps=["report"], reason="bad", gaps=[])
                if turn == 3:
                    assert req["prompt"] == "Layout\nmobile"
                    return dict(
                        steps=["ui"], nodes=[dict(after=[], mobile=True)], reason="Draft B", gaps=[]
                    )
                assert req["graph"] == dict(
                    steps=["ui"], nodes=[dict(after=[], mobile=True, dark=False)]
                )
                assert req["prompt"] == "Dark mode"
                return dict(steps=["ui", "ui"], nodes=[
                    dict(after=[], mobile=True), dict(after=[], dark=True)
                ], reason="Draft C", gaps=[])
            if req["op"] == "ui_tour" and req.get("action") in ("run", "discover"):
                raise AssertionError("No execution was approved")
        if "--session-only" in sys.argv:
            if req["op"] == "models":
                return dict(
                    active="a",
                    items=[
                        dict(id=id, name=name, model=name, hasKey=True, url="http://127.0.0.1")
                        for id, name in [("a", "Model A"), ("b", "Model B")]
                    ],
                )
            if req["op"] == "workspace_ask":
                assert req["profile"] == "b"
                return (
                    dict(answer="Offline reply", sources=[], next="Review")
                    if req.get("digest")
                    else dict(digest="fixture", model="Model B", endpoint="fixture")
                )
            if req.get("action") in ("flow_provider", "flow_plan"):
                assert req["profile"] == "b" and req["prompt"] == "Check layout"
                assert all(
                    v not in json.dumps(req) for v in ("project-example", "127.0.0.1", "LOCAL NOTE")
                )
                if req["action"] == "flow_provider":
                    return dict(name="fixture", digest="locked")
                assert req["approved"] == "locked"
                visual_calls.append("plan")
                return dict(
                    steps=["ui"],
                    gaps=[],
                    reason="Draft " + str(len(visual_calls)),
                    rounds=1,
                    audit="abc",
                    tools=[],
                )
            assert req["op"] not in ("suite","ai","assistant")
        if "--interactions" in sys.argv and req.get("action") in ("provider","vision"):
            assert req["format"]=="visual.v1"
            if req["action"]=="provider":
                return dict(name="fixture",digest="approved-image",format="visual.v1")
            assert req["approved"]=="approved-image"
            visual_calls.append(req["sha"])
            return dict(
                model="fixture", digest=req["approved"], format="visual.v1",
                reference="incorrect" if len(visual_calls)==1 else req["sha"],
                review=dict(status="findings",findings=[
                    dict(kind="overlap",region="E",observation="Sample finding",check="Check")
                ]),
            )
        if "--interactions" in sys.argv and req.get("action") in ("flow_provider","flow_plan"):
            assert len(req["controls"])==3 and req["prompt"] in (
                "Try the input then the button","Ambiguous button","Disabled button","No action"
            )
            if req["prompt"]=="Try the input then the button":
                assert req["shareLabels"] is True
                assert [v.get("label") for v in req["controls"]]==[None,None,"Step"]
                assert "Filter value" not in json.dumps(req)
            else:
                assert "shareLabels" not in req
                assert all(
                    set(v)-{"form","required"}=={"page","type","disabled"} for v in req["controls"]
                )
                assert [v["required"] for v in req["controls"] if v.get("form")==0]==[True]
            if req["action"]=="flow_provider":
                return {"name":"fixture","digest":"draft"}
            assert req["approved"]=="draft"
            if req["prompt"] in ("Ambiguous button", "Disabled button"):
                return {"order":[],"blocked":req["prompt"].split()[0].lower(),"digest":"draft"}
            if req["prompt"]=="No action":
                return {"order":[],"digest":"draft"}
            return {"order":[1,2],"digest":"draft"}
        if "--typed-only" in sys.argv and req["op"] == "workspace_ask":
            facts = req["payload"]["facts"]
            assert not any(v in json.dumps(facts) for v in ("main.py", "/orders", "Service"))
            key = next(k for k, v in facts.items() if v.startswith("#1 · "))
            assert "NOT_RUN" not in facts[key]
            if not req.get("digest"):
                return dict(digest="local", endpoint="fixture", model="local")
            return dict(answer="Evidence link", sources=[key], next="Check")
        if "--typed-only" in sys.argv and req.get("action") in ("flow_provider", "flow_plan"):
            assert "FastAPI" in req["prompt"] and "HTTP 1" in req["prompt"]
            assert not any(
                v in req["prompt"] for v in ("Service", "main.py", "/orders", str(trial))
            )
            if req["action"] == "flow_provider":
                return {"name": "fixture", "digest": "test-only"}
            assert req.get("approved") == "test-only"
            return dict(steps=["suite"], reason="Project plan fixture", gaps=[])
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
            if probe_pick:
                return str(samples / "mutation-example")
            if {"--framework-only","--professional","--sequence","--text-sequence"} & set(sys.argv):
                return str(trial)
            if {"--ports-only", "--typed-only", "--no-suite-only", "--ux-only"} & set(sys.argv):
                return str(trial)
            return str(samples / "project-example")
        req["smoke"] = False
        done = subprocess.run(
            [folder / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"],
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
        first = send(dict(op="inspect", root=str(samples / "example")))["comparison"]
        assert first["gate"] == "BLOCK"
        assert send(dict(op="compare", **first["replay"]))["gate"] == "BLOCK"
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page(viewport={"width": 1220, "height": 800})
    page.set_default_timeout(5000)
    page.on("pageerror", lambda e: print(str(e)[:150]))
    page.expose_function("send", send)
    page.add_init_script("window.__TAURI__={core:{invoke:(_,args)=>window.send(args.request)}}")
    if "--portfolio-only" in sys.argv:
        page.add_init_script("""window.__TAURI_INTERNALS__={}
        window.frameActions=[]
        localStorage.setItem("testos.window.frame","system")
        const native={integrated:true,maximized:false}
        window.__TAURI__={core:{invoke:async(cmd,args)=>{
            if(cmd!=="window_chrome")return window.send(args.request)
            const action=args.action
            frameActions.push(action)
            if(action==="maximize")native.maximized=!native.maximized
            return {...native}
        }}}""")
    page.goto((Path("apps/desktop/dist/index.html").resolve()).as_uri())

    def click(name: str) -> None:
        page.get_by_text(name, exact=True).first.click()

    page.locator(".os-app-tiles a").first.wait_for(timeout=30000)
    if "--text-sequence" in sys.argv:
        import sqlite3
        from contextlib import closing
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from threading import Thread

        from testos_cli.local_fixture import Fixture, create

        trial = Path(temp) / "text"
        trial.mkdir()
        os.environ["TESTOS_PROJECT_HOME"] = temp
        program = Path("testing/form_example/text.py").read_text(encoding="utf8")
        (trial / "adapter.py").write_text(
            program.replace('FAULT = "none"', 'FAULT = "silent"'), encoding="utf8"
        )
        seed = trial / "seed.db"
        with closing(sqlite3.connect(seed)) as db:
            db.executescript("CREATE TABLE notes(ref INTEGER PRIMARY KEY,content TEXT);"
                             "INSERT INTO notes VALUES(5,'Reference');")
        key = create(trial, seed, create(trial, seed, "")["digest"])["fixture"]
        survey = [sys.executable, "-B", "-m", "testos_cli.main", "browser-survey",
                  key, "adapter.py", "brief", "writer", "/notes", "/add", "/change/{id}",
                  "5", "notes", "ref", "--field", "memo=content", "--project", str(trial)]
        local = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(folder / "modules/browsers"))
        review = json.loads(subprocess.check_output(survey, env=local))
        observed = json.loads(subprocess.check_output(
            [*survey, "--approve", review["approve"]], env=local
        ))
        assert observed["status"] == "READY"
        turns: list[str] = []

        class LocalModel(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                assert data["model"] == "offline" and self.path == "/v1/chat/completions"
                content = data["messages"][1]["content"]
                private = ("ExampleOne", "ExampleTwo", "Reference", "memo", "/notes")
                assert all(v not in content for v in private)
                state = json.loads(content)
                answer: dict[str, Any]
                if "goal" in state:
                    answer = dict(actions=[dict(operation="create", values=dict(f1="ExampleOne")),
                                           dict(operation="update", values=dict(f1="ExampleTwo"))])
                    turns.append("draft")
                else:
                    turns.append(state["available"][0])
                    answer = dict(action=turns[-1], ids=state["pending"])
                body = json.dumps(dict(choices=[dict(finish_reason="stop",
                                      message=dict(content=json.dumps(answer)))])).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with HTTPServer(("127.0.0.1", 0), LocalModel) as service:
            Thread(target=service.serve_forever, daemon=True).start()
            page.set_default_timeout(18000)
            try:
                send(dict(op="models", action="save", model="offline",
                          url=f"http://127.0.0.1:{service.server_port}/v1"))
                page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
                page.locator(".wf-tile").filter(has_text="联合验证").click()
                panel = page.locator(".wf-local")
                panel.get_by_text("选择工程目录",exact=True).click()
                panel.get_by_label("配置方式").select_option("sequence")
                panel.get_by_label("表单类型").select_option("text")
                goal_field = panel.get_by_label("测试目标", exact=True)
                goal_field.fill("Create a fictional note")
                panel.get_by_text("预览请求",exact=True).click()
                panel.get_by_text("确认发送",exact=True).wait_for()
                goal_field.fill("Create and edit a fictional note")
                assert not panel.get_by_text("确认发送",exact=True).count()
                panel.get_by_text("预览请求",exact=True).click()
                panel.get_by_text("确认发送",exact=True).wait_for()
                assert not turns
                panel.get_by_text("确认发送",exact=True).click()
                panel.get_by_text("ExampleTwo",exact=False).first.wait_for()
                panel.locator(".wf-form-source").evaluate("el=>el.scrollIntoView({block:'center'})")
                for theme in ("light","dark"):
                    page.locator(".os-theme select").select_option(theme,force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
                    page.screenshot(path=f"work/text-desktop-{theme}.png",animations="disabled")
                panel.locator(".wf-form-source").get_by_text("核对并绑定计划",exact=True).click()
                panel.get_by_text("计划已固定",exact=False).wait_for()
                click("预览并执行")
                audit = page.locator(".wf-review")
                audit.locator(".wf-local-scope").filter(has_text="ExampleTwo").wait_for()
                assert "memo = ExampleOne" in audit.inner_text()
                assert audit.get_by_text("运行工作流",exact=True).is_disabled()
                assert turns == ["draft"]
                audit.locator("input[type=checkbox]").check()
                click("运行工作流")
                reports = page.locator(".wf-result[data-state=review]")
                report = reports.filter(has_text="SQLite").first
                report.wait_for(timeout=65000)
                assert "修改 · BLOCK" in report.inner_text()
                assert "update.visible_result" in report.inner_text()
                assert "update.saved_text" in report.inner_text() and Fixture(trial, key).matches()
                assert "数据库中的记录与提交内容不一致" in report.inner_text()
                report.locator(".wf-local-read summary").click()
                report.get_by_text("重新核对证据").click()
                report.get_by_text("原始证据已核对",exact=False).wait_for()
                assert turns == ["draft", "fill", "submit", "fill", "submit"]
                print("Desktop text plan, packaged bridge, BLOCK, restored and rechecked", turns)
                page.screenshot(path="work/text-desktop-result.png",animations="disabled")
            except BaseException:
                print(page.locator("main").inner_text()[-1000:])
                page.screenshot(path="work/text-desktop-error.png",animations="disabled")
                raise
            finally:
                service.shutdown()
        browser.close()
        raise SystemExit(0)
    if "--sequence" in sys.argv:
        import asyncio
        import shutil
        import sqlite3
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import closing

        from testos_cli.local_fixture import Fixture, create
        from testos_cli.mcp_server import create_server

        trial=Path(temp)/"sequence"
        trial.mkdir()
        os.environ["TESTOS_PROJECT_HOME"]=temp
        subprocess.run(["git","init","-q",str(trial)],check=True)
        src=Path("testing/form_example")
        harness=trial/"harness.py"
        shutil.copyfile(src/"lifecycle.py",harness)
        seed=trial/"seed.db"
        with closing(sqlite3.connect(seed)) as db:
            db.executescript("CREATE TABLE samples(id INTEGER PRIMARY KEY,score INTEGER);"
                             "INSERT INTO samples VALUES(1,2),(2,3);")
        key=create(trial,seed,create(trial,seed,"")["digest"])["fixture"]
        ticket=json.loads(subprocess.check_output([sys.executable,"-B","-m","testos_cli.main",
            "form-check",str(src/"sequence.json"),"--adapter",str(harness),
            "--project",str(trial),"--fixture",key,"--workflow"]))
        assert ticket["status"]=="PREVIEW"
        discovery = [sys.executable, "-B", "-m", "testos_cli.main", "form-discover",
            harness.name, "--project", str(trial), "--fixture", key, "--source", "rule_v1",
            "--role", "editor", "--entry", "/home", "--result", "/overview",
            "--readback", "/summary", "--api-field", "sum", "--metric", "total",
            "--table", "samples", "--key", "id", "--column", "score",
            "--create-page", "/new", "--update-page", "/edit", "--delete-page", "/remove"]
        pin = json.loads(subprocess.check_output(discovery))
        assert pin["status"] == "PREVIEW"
        profile = json.loads(subprocess.check_output([*discovery, "--approve", pin["digest"]]))
        assert profile["execution"] == "NOT_RUN" and profile["recovery"] == "UNCHANGED"
        page.set_default_timeout(18000)
        page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
        page.locator(".wf-tile").filter(has_text="联合验证").click()
        panel=page.locator(".wf-local")
        try:
            panel.get_by_text("选择工程目录",exact=True).click()
            panel.get_by_label("配置方式").select_option("sequence")
            builder = panel.locator(".wf-form-editor")
            builder.get_by_text("用 AI 建议数值样本").click()
            for goal in ("Add one", "Count records", "Sum values"):
                builder.get_by_label("公开需求").fill(goal)
                builder.get_by_text("预览请求", exact=True).click()
                builder.get_by_text("确认发送", exact=True).click()
                if goal=="Add one":
                    builder.get_by_text("Which measure?", exact=False).wait_for()
                elif goal=="Count records":
                    builder.get_by_text("建议与已核对", exact=False).wait_for()
                else:
                    builder.get_by_text("采用建议步骤", exact=True).click()
                if goal!="Sum values":
                    assert not builder.get_by_text("采用建议步骤").count()
            assert builder.locator("li").count()==1
            assert not list(Path(temp).glob("*/form-checks/*/approved.json"))
            builder.get_by_text("撤回最后一步").click()
            builder.get_by_text("用 AI 建议数值样本").click()
            field=panel.get_by_label("本机计划引用")
            field.fill("bad")
            attach=panel.get_by_text("核对并绑定计划",exact=True)
            assert attach.is_disabled()
            field.fill(ticket["workflow"])
            for theme in ("light","dark"):
                page.locator(".os-theme select").select_option(theme,force=True)
                page.locator(f'html[data-theme="{theme}"]').wait_for()
                assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
                page.screenshot(path=f"work/sequence-desktop-{theme}.png",animations="disabled")
            attach.click()
            panel.get_by_text("计划已固定",exact=False).wait_for()
            click("预览并执行")
            audit=page.locator(".wf-review")
            audit.get_by_text("POST /save/remove",exact=False).first.wait_for()
            assert audit.get_by_text("运行工作流",exact=True).is_disabled()
            assert not list(Path(temp).glob("*/form-checks/*/approved.json"))
            audit.locator("input[type=checkbox]").check()
            click("运行工作流")
            report=page.locator(".wf-result[data-state=done]").filter(has_text="SQLite").first
            report.wait_for(timeout=100000)
            assert "删除 · PASS" in report.inner_text() and Fixture(trial,key).matches()
            report.locator(".wf-local-read summary").click()
            report.get_by_text("重新核对证据").click()
            report.get_by_text("原始证据已核对",exact=False).wait_for()
            tag=report.locator(".wf-local-read code").first.inner_text().split("--measurement ")[1]
            assert tag.startswith("form:")
            form_server=create_server(project=trial,local_only=True,measurement=tag)
            async def verify_receipt()->Any:
                assert [t.name for t in await form_server.list_tools()]==["get_form_result"]
                _,reply=await form_server.call_tool("get_form_result",{})
                return reply

            with ThreadPoolExecutor(max_workers=1) as pool:
                reply=pool.submit(asyncio.run, verify_receipt()).result(timeout=20)
            assert reply["gate"]=="PASS" and reply["release"]=="UNDECIDED"
            assert not any(x in str(reply) for x in ("editor","samples","score",str(trial)))
            print("Desktop + CLI + packaged bridge + MCP", reply["steps"],reply["recovery"])
            page.screenshot(path="work/sequence-result.png",animations="disabled")
        except BaseException:
            print(page.locator("main").inner_text()[-900:])
            page.screenshot(path="work/sequence-error.png",animations="disabled")
            raise
        browser.close()
        raise SystemExit(0)
    if "--guided-only" in sys.argv:
        page.set_default_timeout(10000)
        page.context.set_offline(True)
        composer = page.locator(".os-intent-composer")
        composer.get_by_label("会话模型").select_option("g")
        composer.locator("textarea").fill("Layout")
        composer.get_by_text("添加网址").click()
        composer.get_by_label("网站地址").fill("http://127.0.0.1:8345/orders")
        composer.locator("input[type=file]").set_input_files(
            dict(name="fixture.txt", mimeType="text/plain", buffer=b"public test must pass")
        )
        composer.get_by_text("fixture.txt", exact=False).wait_for()
        composer.locator("button[type=submit]").click()
        mission = page.locator(".mission")
        mission.get_by_text("What views?").wait_for()
        mission.get_by_text("public test must pass", exact=True).last.wait_for()
        mission.get_by_label("补充需求", exact=True).fill("mobile")
        click("补充并重新起草")
        click("恢复上次草案")
        mission.get_by_text("What views?").wait_for()
        mission.get_by_label("补充需求", exact=True).fill("mobile")
        click("补充并重新起草")
        mission.get_by_text("Draft B", exact=True).wait_for()
        click("启动浏览器自检")
        mission.get_by_text("自检失败，请在驱动中心检查 Chromium 后重试").wait_for()
        click("启动浏览器自检")
        mission.get_by_text("自检通过 · Chromium fixture").wait_for()
        page.screenshot(path="work/agent49-draft.png", full_page=True)
        click("采用草案")
        inspector = page.locator(".flow-inspector")
        assert inspector.get_by_label("追加窄屏", exact=True).is_checked()
        page.locator(".agent-toggle").click()
        agent = page.locator(".agent-panel")
        agent.get_by_label("助手模式").select_option("model")
        agent.locator("textarea").fill("Dark mode")
        agent.locator("textarea").press("Enter")
        page.locator(".flow-ai").get_by_text("Draft C", exact=True).wait_for()
        click("合并为同一页面的视口检查")
        click("采用草案")
        assert inspector.get_by_label("追加窄屏", exact=True).is_checked()
        assert inspector.get_by_label("追加暗色", exact=True).is_checked()
        assert inspector.locator("input[type=url]").input_value() == "http://127.0.0.1:8345/orders"
        assert not page.locator(".wf-review").count()
        assert visual_calls == ["model", "model", "model", "browser", "browser", "model"]
        page.locator(".os-theme select").select_option("dark")
        page.get_by_role("button", name="新建工作流标签").click()
        page.locator(".wf-document:visible").get_by_role("button", name="空白工作流").click()
        page.locator(".agent-toggle").click()
        assert not agent.get_by_text("Dark mode", exact=True).count()
        agent.get_by_label("关闭助手").click()
        page.reload()
        page.locator(".os-brand").first.click()
        composer.get_by_label("起草方式").select_option("manual")
        composer.locator("input[type=file]").set_input_files(
            dict(name="data.csv", mimeType="text/csv", buffer=b"input,expected\n5,true")
        )
        composer.get_by_text("data.csv", exact=False).wait_for()
        composer.locator("button[type=submit]").click()
        mission.locator(".plan-observation input[type=checkbox]").check()
        mission.get_by_text("检查网站", exact=True).click()
        page.get_by_text("测试数据需要代码测试步骤，请添加步骤或取消选择。").wait_for()
        mission.get_by_text("代码审查", exact=True).click()
        page.locator(".loose-form").wait_for()
        assert "5" in page.locator(".loose-form textarea").input_value()
        click("预览并执行")
        page.locator(".audit-action[data-code=INPUT]").wait_for()
        assert not page.locator(".wf-review input").count()
        page.screenshot(path="work/agent49-input-dark.png", animations="disabled")
        assert visual_calls.count("model") == 4
        page.reload()
        page.locator(".os-brand").first.click()
        composer.get_by_label("起草方式").select_option("manual")
        composer.locator("textarea").fill("Load")
        composer.locator("button[type=submit]").click()
        mission.get_by_text("手动选择步骤", exact=True).click()
        click("+ 性能测试")
        click("填写本机参数")
        load = mission.locator(".plan-load")
        load.locator("input").nth(0).fill("http://127.0.0.1:9001/health")
        load.locator("input").nth(1).fill("ready")
        load.locator('input[type="number"]').nth(0).fill("2")
        page.screenshot(path="work/agent49-load.png", animations="disabled")
        click("采用草案")
        settings = inspector.locator(".wf-quick")
        assert settings.locator("input").nth(1).input_value() == "ready"
        assert settings.locator('input[type="number"]').first.input_value() == "2"
        assert not page.locator(".wf-review,.wf-result").count()
        assert visual_calls.count("model") == 4
        print("Local performance settings copied to the plan without submitting load")
        print("Local data compatibility, review before applying and tab isolation OK")
        print("Follow-up, rejected draft, browser recovery and anonymous edit OK")
        sys.exit(0)
    if "--session-only" in sys.argv:
        page.set_default_timeout(12000)
        page.context.set_offline(True)
        assert not page.get_by_text("试跑内置样例").count()
        composer = page.locator(".os-intent-composer")
        composer.get_by_label("会话模型").select_option("b")
        composer.locator("textarea").fill("Check layout")
        composer.get_by_text("选择目录").click()
        composer.get_by_text("project-example", exact=False).first.wait_for()
        composer.get_by_text("添加网址").click()
        composer.get_by_label("网站地址").fill("http://127.0.0.1:8345/orders")
        composer.locator("input[type=file]").set_input_files(
            dict(name="local.txt", mimeType="text/plain", buffer=b"LOCAL NOTE")
        )
        composer.get_by_text("local.txt", exact=False).wait_for()
        assert not visual_calls
        composer.locator("button[type=submit]").click()
        for i in range(1, 8):
            page.locator(".mission").get_by_text("Draft " + str(i), exact=True).wait_for()
            if i < 7:
                click("请 AI 起草计划")
        assert len(visual_calls) == 7
        click("采用草案")
        assert (
            page.locator(".flow-inspector input[type=url]").input_value()
            == "http://127.0.0.1:8345/orders"
        )
        page.locator(".agent-toggle").click()
        agent = page.locator(".agent-panel")
        assert agent.get_by_label("会话模型").input_value() == "b"
        agent.get_by_text("Check layout", exact=True).wait_for()
        agent.locator("textarea").fill("Explain")
        agent.locator("textarea").press("Enter")
        agent.get_by_text("Offline reply", exact=True).wait_for()
        agent.get_by_label("关闭助手").click()
        bar = page.locator(".wf-tabstrip")

        def add_tab() -> None:
            bar.get_by_label("新建工作流标签").click()

        def close_tab(num: int) -> None:
            bar.get_by_label("关闭标签 " + str(num)).click()

        def rename_tab(value: str) -> None:
            name = page.locator(".wf-document:visible input[aria-label=工作流名称]").first
            name.fill(value)
            name.blur()

        rename_tab("Alpha")
        add_tab()
        page.locator(".agent-toggle").click()
        assert not agent.get_by_text("Offline reply", exact=True).count()
        assert agent.get_by_label("会话模型").input_value() == ""
        agent.get_by_label("关闭助手").click()
        bar.get_by_text("Alpha").click()
        page.locator(".agent-toggle").click()
        agent.get_by_text("Offline reply", exact=True).wait_for()
        agent.get_by_label("关闭助手").click()
        bar.locator("div").last.locator("button").first.click()
        close_tab(1)
        page.get_by_role("dialog").get_by_text("取消").click()
        assert bar.locator("div").count() == 2
        close_tab(1)
        page.get_by_role("dialog").get_by_text("保存并关闭").click()
        page.locator(".wf-document:visible .wf-tile").first.wait_for()
        assert bar.is_visible() and bar.locator("div").count() == 1
        close_tab(1)
        assert bar.is_visible() and bar.locator("div").count() == 1
        page.keyboard.press("Control+Shift+T")
        bar.get_by_text("Alpha").wait_for()
        bar.locator("div button").first.click()
        page.locator(".wf-document:visible .wf-tile").first.click()
        rename_tab("Beta")
        add_tab()
        page.locator(".wf-document:visible .wf-tile").first.click()
        rename_tab("Gamma")
        bar.get_by_text("Beta").click()
        close_tab(1)
        page.get_by_role("dialog").get_by_text("放弃更改").click()
        assert bar.locator("div span").all_text_contents() == ["Alpha", "Gamma"]
        assert bar.locator("[aria-current=page] span").inner_text() == "Alpha"
        close_tab(2)
        page.get_by_role("dialog").get_by_text("放弃更改").click()
        assert bar.locator("div span").all_text_contents() == ["Alpha"]
        page.locator(".os-brand").first.click()
        page.locator(".intent-links button").first.click()
        library = page.locator(".template-browser")
        library.locator("article").first.get_by_text("收藏", exact=True).click()
        library.get_by_text("已收藏", exact=True).click()
        assert library.locator("article").count() == 1
        library.get_by_text("刷新官方模板").click()
        library.get_by_text("无法更新", exact=False).wait_for()
        assert library.locator("article").count() == 1
        assert not page.locator(".wf-result,.wf-review").count()
        library.get_by_text("我的模板", exact=True).click()
        library.locator("article").filter(has_text="Alpha").get_by_text("使用模板").click()
        target = page.locator(".flow-inspector input[type=url]")
        assert target.input_value() == ""
        assert not page.locator(".wf-result,.wf-review").count()
        if os.getenv("TESTOS_LIVE_REGISTRY") == "1":
            page.context.set_offline(False)
            page.locator(".os-brand").first.click()
            page.locator(".intent-links button").first.click()
            library.get_by_text("刷新官方模板").click()
            library.get_by_text("官方签名", exact=True).wait_for(timeout=25000)
            print("Verified recipes", library.locator("article").count())
            library.locator("article").first.get_by_text("查看与安装", exact=True).click()
            dialog = page.locator(".ext-detail[open]")
            dialog.get_by_text("安装", exact=True).click()
            page.locator(".decision-accept").click()
            dialog.get_by_text("停用", exact=True).wait_for()
            page.keyboard.press("Escape")
            page.context.set_offline(True)
            library.get_by_text("刷新官方模板").click()
            library.get_by_text("无法更新", exact=False).wait_for()
            library.locator("article").first.get_by_text("使用模板", exact=True).click()
            page.locator(".wf-node").first.wait_for()
            assert not page.locator(".wf-result,.wf-review").count()
            print("Signed catalog, local install, offline cache to graph OK")
        print(
            "Profile B, local attachments, 7 drafts, assistant, tab cancel/save/restore/discard, "
            "neighbors, offline favorites and clean personal copy OK"
        )
        sys.exit(0)
    if "--typed-only" in sys.argv or "--ports-only" in sys.argv:
        page.set_default_timeout(14000)
        trial = Path(temp) / "Service"
        trial.mkdir()
        (trial / "main.py").write_text(
            'from fastapi import FastAPI\napp=FastAPI()\n@app.get("/orders")\n'
            "async def read(): pass\ndef eligible(total):\n    return total >= 100\n"
        )
        (trial / "test_main.http").write_text("GET http://127.0.0.1/never-requested")
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.get_by_role("button", name="空白工作流").click()

        def add_input(name: str) -> None:
            page.locator(".wf-document:visible").get_by_text("节点库", exact=True).click()
            page.locator(".in-option:visible").filter(has_text=name).click()

        add_input("工程项目")
        click("选择项目并审查")
        click("生成源码分析工作流")
        page.locator(".wf-discovery summary").click()
        assert "FastAPI" in page.locator(".wf-discovery").inner_text()
        assert "/orders" in page.locator(".wf-discovery").inner_text()
        assert "test_main.http" in page.locator(".wf-discovery").inner_text()
        assert not page.get_by_text("没有测试文件，可先检查源码语法").count()
        assert page.locator(".wf-node.in-source").count() == 1
        heights = set()
        for node in page.locator(".wf-node").all():
            bounds = node.bounding_box()
            assert bounds is not None, "Workflow node is not visible"
            heights.add(bounds["height"])
        assert len(heights) == 1
        if "--ports-only" in sys.argv:
            page.locator(".wf-project-badge").click()
            assert page.locator(".wf-project-fields input").input_value()=="Service"
            assert not page.evaluate("localStorage.getItem('testos.project-index.1.desktop')")
            click("保存新版本")
            page.locator(".wf-node[data-kind=suite] .wf-body").first.click()
            page.get_by_text("所属项目 · Service", exact=True).first.wait_for()
            add_input("测试数据")
            field = page.locator(".loose-form textarea")
            assert not field.input_value()
            out = page.locator(".in-source[data-type=samples] .out")
            socket = page.locator("[data-socket=samples]")

            def wire() -> Locator:
                return page.locator('.react-flow__edge[aria-label="测试数据"]')

            out.drag_to(page.locator("[data-socket=requirement]"))
            assert wire().count() == 0
            out.drag_to(socket)
            wire().wait_for()
            assert field.input_value() == ""
            click("预览并执行")
            assert not page.locator(".wf-review input").count()
            pending = page.locator('.wf-review [data-code="INPUT"]')
            assert "测试数据" in pending.inner_text() and "代码测试" in pending.inner_text()
            pending.click()
            assert page.locator(".loose-form").is_visible()
            click("填入示例")
            click("应用输入")
            page.locator(".in-source[data-type=samples][data-loose=false]").wait_for()

            def edge_click(button: Literal["left", "right"]) -> None:
                pt = (
                    wire()
                    .locator(".react-flow__edge-path")
                    .evaluate("""el=>{
                    const mid=el.getPointAtLength(el.getTotalLength()/2);
                    const p=mid.matrixTransform(el.getScreenCTM());
                    return [p.x,p.y]
                }""")
                )
                page.mouse.click(*pt, button=button)

            edge_click("right")
            click("删除连线")
            assert not wire().count()
            page.locator(".in-source[data-type=samples] .wf-head").click()
            assert "100" in field.input_value()
            click("撤销")
            wire().wait_for()
            edge_click("left")
            page.keyboard.press("Delete")
            assert not wire().count()
            out.drag_to(socket)
            wire().wait_for()
            assert page.locator(".in-source[data-type=samples]").count() == 1
            page.screenshot(path="work/rf-port.png", animations="disabled")
            click("节点库")
            page.locator(".flow-library").get_by_text("代码测试", exact=True).click()
            endpoint = wire().locator(".react-flow__edgeupdater-target")
            endpoint.drag_to(page.locator("[data-socket=samples]").last)
            sockets = page.locator("[data-socket=samples]")

            def connections() -> list[str]:
                values = sockets.evaluate_all("els=>els.map(n=>n.parentElement.dataset.bound)")
                assert isinstance(values, list) and all(isinstance(v, str) for v in values)
                return values

            assert connections() == ["false", "true"]
            page.keyboard.press("Control+z")
            assert connections() == ["true", "false"]
            page.keyboard.press("Control+y")
            assert connections() == ["false", "true"]
            print("Empty input, preflight, apply, unlink, retain data, reconnect, undo/redo OK")
            sys.exit(0)
        click("用项目摘要起草计划")
        assert "/orders" not in page.locator(".flow-ai textarea").first.input_value()
        page.locator(".flow-ai").get_by_text("AI 生成工作流", exact=True).click()
        page.get_by_text("Project plan fixture", exact=True).wait_for()
        click("采用草案")
        assert page.locator(".in-source[data-type=project]").count() == 1
        assert not page.locator(".wf-review").count()
        page.screenshot(path="work/typed-discovery.png")
        click("预览并执行")
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").filter(has_text="CHECKED").first.wait_for()
        page.locator(".flow-log header button").click()
        page.locator(".agent-toggle").click()
        assistant = page.locator(".agent-panel")
        assistant.get_by_label("附上页面摘要").check()
        assistant.locator("textarea").fill("Explain this result")
        assistant.get_by_text("预览问题", exact=True).click()
        assistant.get_by_text("确认发送", exact=True).click()
        assistant.get_by_text("Evidence link", exact=True).wait_for()
        assistant.get_by_text("引用依据", exact=False).first.click()
        assistant.get_by_text("查看节点证据", exact=True).click()
        page.locator(".flow-inspector").get_by_text("CHECKED", exact=False).first.wait_for()
        assert not page.locator(".wf-review").count()
        page.screenshot(path="work/agent49-proof.png", animations="disabled")
        print("Scoped citation opened original step evidence, no resubmission")
        page.get_by_role("button", name="新建工作流标签").click()
        page.locator(".wf-document:visible").get_by_role("button", name="空白工作流").click()
        assert page.locator(".wf-node:visible").count() == 1
        page.locator(".wf-document:visible input[aria-label=工作流名称]").first.fill("Independent")
        page.locator(".wf-tabstrip div button").first.click()
        assert (
            "Service"
            in page.locator(".wf-document:visible input[aria-label=工作流名称]").first.input_value()
        )
        add_input("测试需求")
        if import_case:
            document = office_part(
                "word/document.xml",
                '<w:document xmlns:w="urn:test"><w:body><w:p><w:r><w:t>PrivateNote</w:t>'
                '</w:r></w:p><w:p><w:r><w:t>Orders must exceed 100</w:t></w:r></w:p>'
                '</w:body></w:document>',
            )
            if "--office-fixture" in sys.argv:
                document = Path("work/in39-fixture/rule.docx").read_bytes()
            page.get_by_label("导入需求文档").set_input_files(
                dict(name="rule.docx", mimeType="application/zip", buffer=document)
            )
            page.get_by_text("Orders must exceed 100", exact=True).wait_for()
            assert not page.locator(".loose-form textarea").input_value()
            click("Orders must exceed 100")
            assert page.locator(".loose-form textarea").input_value()=="Orders must exceed 100"
        else:
            page.locator(".loose-form textarea").fill("Only above 100 qualifies")
        first = page.locator(".in-source[data-type=requirement] .out")
        first.drag_to(page.locator(".wf-node[data-kind=suite] [data-socket=requirement]"))
        page.locator(".in-source[data-type=requirement][data-loose=false]").wait_for()
        click("撤销")
        page.locator(".in-source[data-type=requirement][data-loose=true]").wait_for()
        click("重做")
        add_input("测试数据")
        file = page.locator(".loose-form input[type=file]")
        if import_case:
            sheet = "xl/worksheets/sheet1.xml"
            xml = (
                '<worksheet><sheetData><row><c r="A1" t="inlineStr"><is><t>amount</t></is></c>'
                '<c r="B1" t="inlineStr"><is><t>result</t></is></c>'
                '<c r="C1" t="inlineStr"><is><t>extra</t></is></c></row>'
                + "".join(
                    f'<row><c r="A{i}"><v>{amount}</v></c>'
                    f'<c r="B{i}" t="b"><v>{int(amount>100)}</v></c>'
                    f'<c r="C{i}" t="inlineStr"><is><t>UnusedCell</t></is></c></row>'
                    for i, amount in enumerate((99, 100, 101), 2)
                ) + "</sheetData></worksheet>"
            )
            if "--office-fixture" in sys.argv:
                for name in ("openpyxl", "xlsxwriter"):
                    file.set_input_files(Path(f"work/in39-fixture/{name}.xlsx"))
                    page.locator("[data-column=field]").select_option("0")
                    page.locator("[data-column=expected]").select_option("1")
                    assert "100 → false" in page.locator(".mapping-grid pre").inner_text()
                    page.locator(".mapping-grid").get_by_text("取消", exact=True).click()
                print("Word document and Excel inline / shared strings OK")
            for body in (xml.replace("<v>99", "<f>1</f><v>99"), xml):
                file.set_input_files(dict(
                    name="data.xlsx", mimeType="application/zip", buffer=office_part(sheet, body)
                ))
                if "<f>" in body:
                    page.locator(".source-import [role=alert]").wait_for()
                    assert not page.locator(".loose-form textarea").input_value()
            page.locator("[data-column=field]").select_option("0")
            assert page.get_by_role("button", name="应用映射").is_disabled()
            page.locator("[data-column=expected]").select_option("1")
            assert "100 → false" in page.locator(".mapping-grid pre").inner_text()
            page.locator(".mapping-grid").scroll_into_view_if_needed()
            assert page.locator(".mapping-grid").evaluate("el=>el.scrollWidth<=el.clientWidth")
            page.screenshot(path="work/import39-preview.png")
        else:
            file.set_input_files(dict(
                name="data.csv", mimeType="text/csv",
                buffer=b"input,expected\n99,false\n100,false\n101,true",
            ))
        click("应用映射")
        page.locator(".loose-form textarea").first.wait_for()
        page.wait_for_function(
            "document.querySelector('.loose-form textarea').value.includes('100')"
        )
        click("绑定到节点")
        click("预览并执行")
        page.locator('[data-code="SAMPLES"]').click()
        click("核对并采用样本")
        page.locator(".project-selection").filter(has_text="补充样本").wait_for()
        if import_case:
            state = page.evaluate("JSON.stringify(localStorage)")
            assert "PrivateNote" not in state and "UnusedCell" not in state
        page.locator(".os-theme select").select_option("dark", force=True)
        page.locator('html[data-theme="dark"]').wait_for()
        page.evaluate(
            "Promise.all(document.getAnimations().filter(a => "
            "a.effect.getTiming().iterations === 1).map(a=>a.finished.catch(()=>{})))"
        )
        page.mouse.move(50, 50)
        page.screenshot(path="work/typed-inputs.png")
        page.locator(".wf-document:visible").get_by_text("预览并执行", exact=True).click()
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").filter(has_text="预期 false").first.wait_for()
        assert "BLOCK" in page.locator(".wf-result").first.inner_text()
        page.locator(".wf-tabstrip div").last.locator("button").first.click()
        assert (
            page.locator(".wf-document:visible input[aria-label=工作流名称]").first.input_value()
            == "Independent"
        )
        assert not page.locator(".wf-result:visible").count()
        page.get_by_role("button", name="关闭标签 2").click()
        click("放弃更改")
        assert page.locator(".wf-result:visible").count()
        page.locator(".flow-log header button").click()
        page.locator(".in-source[data-type=samples] .wf-head").click()
        page.locator(".input-editor textarea").fill('[{"input":100,"expected":true}]')
        click("更新共享输入")
        click("预览并执行")
        page.locator('[data-code="SAMPLES"]').wait_for()
        assert not page.locator(".wf-review input").count()
        assert "suite" not in operations
        print(
            "Static FastAPI analysis, HTTP inventory, AI draft fixture, draft ports, "
            + ("DOCX and XLSX" if import_case else "CSV")
            + " boundary counterexample, JSON reapproval, undo and separate tabs OK"
        )
        sys.exit(0)
    if "--professional" in sys.argv:
        import sqlite3
        from contextlib import closing
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        trial = Path(temp) / "demo"
        trial.mkdir()
        subprocess.run(["git", "init", "-q", str(trial)], check=True)
        (trial / "module.py").write_text("value=1")
        with closing(sqlite3.connect(trial / "sample.db")) as db:
            db.executescript("CREATE TABLE sample(n INTEGER); INSERT INTO sample VALUES(1),(2);")
        traffic: list[str] = []

        class PublicSite(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                traffic.append(self.path)
                self.send_response(200)
                self.send_header(
                    "Content-Type", "text/html" if self.path == "/" else "application/json"
                )
                self.end_headers()
                self.wfile.write(
                    b"<!doctype html><html lang=en><title>Local</title><main>"
                    b"<label>Search<input></label></main>"
                    if self.path == "/"
                    else b'{"data":[1,2],"status":"ready"}'
                )

            def log_message(self, *args: object) -> None:
                pass

        page.set_default_timeout(15000)
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        with ThreadingHTTPServer(("127.0.0.1", 0), PublicSite) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            origin = f"http://127.0.0.1:{server.server_port}"
            page.locator(".wf-tile").filter(has_text="联合验证").click()
            panel = page.locator(".wf-local")
            try:
                panel.get_by_text("选择工程目录", exact=True).click()
                panel.get_by_label("服务地址").fill(origin)
                panel.get_by_text("扫描工程并预览").click()
                discover = panel.get_by_text("确认访问并发现控件")
                discover.wait_for()
                assert not traffic
                discover.click()
                panel.get_by_text("可逆操作 1", exact=False).wait_for()
                assert traffic == ["/"], traffic
                traffic.clear()
                for name, value in (
                    ("GET 路径", "/list"),
                    ("数组字段", "data"),
                    ("工程根目录的 SQLite 文件", "sample.db"),
                    ("表名", "sample"),
                    ("预期行数", "2"),
                    ("负载路径", "/check"),
                    ("响应关键字", "ready"),
                    ("P95 上限", "3000"),
                ):
                    panel.get_by_label(name).fill(value)
                for theme, width in (("light", 1220), ("dark", 960)):
                    page.set_viewport_size({"width": width, "height": 800})
                    page.locator(".os-theme select").select_option(theme, force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                    panel.get_by_text("保存到节点").scroll_into_view_if_needed()
                    page.screenshot(path=f"work/professional-{theme}.png", animations="disabled")
                page.set_viewport_size({"width": 1366, "height": 850})
                panel.get_by_text("保存到节点").click()
                panel.get_by_text("计划已固定", exact=False).wait_for()
                click("预览并执行")
                audit = page.locator(".wf-review")
                audit.locator("input[type=checkbox]").check()
                assert not traffic and "sample.db" in audit.inner_text()
                page.screenshot(path="work/professional-preview.png", animations="disabled")
                click("运行工作流")
                joint_result = (
                    page.locator(".wf-result[data-state=done]").filter(has_text="SQLite").first
                )
                joint_result.wait_for(timeout=60000)
                assert (
                    "UI OBSERVED" in joint_result.inner_text()
                    and "API PASS" in joint_result.inner_text()
                    and "k6 PASS" in joint_result.inner_text()
                )
                joint_result.locator(".wf-local-read summary").click()
                joint_result.get_by_text("重新核对证据").click()
                joint_result.get_by_text("原始证据已核对", exact=False).wait_for()
                assert "--local-only --verification" in joint_result.inner_text()
                page.screenshot(path="work/professional-result.png")
                click("返回测试方式")
                page.locator(".wf-tile").filter(has_text="性能测试").click()
                quick = page.locator(".wf-quick")
                quick.get_by_label("负载方式").select_option("spike")
                quick.get_by_label("本机网址").fill(origin + "/check")
                quick.get_by_label("响应关键字").fill("ready")
                assert quick.get_by_label("并发用户").input_value() == "2"
                assert quick.get_by_label("P95 上限").input_value() == ""
                traffic.clear()
                click("预览并执行")
                audit.locator("input[type=checkbox]").check()
                assert "仅观测延迟" in audit.inner_text() and not traffic
                click("运行工作流")
                measured = page.locator(".wf-result").filter(has_text="NOT_ASSESSED").first
                measured.wait_for(timeout=60000)
                assert "INCONCLUSIVE" in measured.inner_text() and traffic
                assert "P95 < 0" not in measured.inner_text()
                measured.locator(".wf-local-read summary").click()
                measured.get_by_text("重新核对证据").click()
                measured.get_by_text("原始证据已核对", exact=False).wait_for()
                assert "--measurement" not in measured.inner_text()
                print(
                    "Scoped discovery, both themes, composite checks and evidence readback, "
                    "observation without latency objective OK"
                )
            except Exception:
                page.screenshot(path="work/professional-error.png")
                print(page.locator("body").inner_text()[-1450:])
                raise
            finally:
                server.shutdown()
        sys.exit(0)
    if "--ux-only" in sys.argv:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread

        page.set_default_timeout(15000)
        page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
        page.get_by_role("button",name="空白工作流").click()
        click("节点库")
        page.locator(".in-option").filter(has_text="测试需求").click()
        numeric = "--numeric" in sys.argv
        requirement = "Each pack contains four units." if numeric else "订单金额正确"
        if "--logic" in sys.argv:
            requirement = "Only scores strictly above the threshold qualify."
        page.locator(".loose-form textarea").fill(requirement)
        click("步骤")
        pending = page.locator(".flow-list .step-loose .step-chip")
        assert "未连接" in pending.inner_text()
        pending.click()
        assert page.locator(".loose-form textarea").input_value()==requirement
        click("画布")
        page.locator(".in-source[data-loose=true]").wait_for()
        page.screenshot(path="work/ux-input.png")
        page.locator(".loose-form").locator("../..").get_by_text("完成",exact=True).click()
        click("返回测试方式")
        page.locator(".wf-resume summary").click()
        page.locator(".wf-resume button").first.click()
        page.locator(".in-source[data-loose=true]").wait_for()
        click("节点库")
        page.locator(".wf-row").filter(has_text="代码测试").first.click()
        page.locator(".in-source").click()
        assert page.locator(".loose-form textarea").input_value()==requirement
        click("绑定到节点")
        page.locator('.react-flow__edge.input-edge').wait_for()
        trial = Path(temp)/"SourceOnly"
        trial.mkdir()
        (trial/"logic.py").write_text(
            "def units(packs): return packs * 3\n" if numeric
            else "def eligible(total):\n    return total > 100\n"
        )
        (trial/"more.py").write_text("def store(a=[]):\n    return a\n")
        if "--logic" in sys.argv:
            (trial/"logic.py").write_text(
                "def qualifies(score, minimum):\n    if score < 0: return False\n"
                "    return score >= minimum\n"
            )
        click("选择项目并审查")
        page.locator(".source-recommend").wait_for()
        field=page.get_by_label("工作流名称",exact=True).first
        assert "SourceOnly" in field.input_value(),field.input_value()
        page.get_by_text("可变默认参数",exact=False).first.wait_for()
        page.screenshot(path="work/ux-source.png")
        if "--logic" in sys.argv:
            checks = page.locator(".wf-logic")
            checks.locator("summary").click()
            assert checks.locator("textarea").first.input_value()==requirement
            checks.locator(".wf-logic-cases").fill('[{"args":[0,7],"range":[0,5,7],"expected":false}]')
            click("核对并采用逻辑样本")
            page.locator(".project-selection").filter(has_text="qualifies").wait_for()
            click("预览检查范围")
            page.locator(".wf-review input").check()
            click("运行工作流")
            logic_result=page.locator(".wf-result").first
            logic_result.filter(has_text="输入 [7,7]").wait_for()
            assert "实际 true" in logic_result.inner_text() and "BLOCK" in logic_result.inner_text()
            print("Logic counterexample",logic_result.inner_text()[:400])
            page.screenshot(path="work/seq-logic.png")
            sys.exit(0)
        if numeric:
            examples = page.locator(".project-methods .wf-boundaries")
            examples.locator("summary").click()
            for i,value in enumerate(["-4","0","4"]):
                examples.locator(".project-probe input").nth(i).fill(value)
            click("核对并采用样本")
            page.locator(".project-selection").filter(has_text="补充样本").wait_for()
            click("预览检查范围")
            page.locator(".wf-review input").check()
            click("运行工作流")
            numeric_result = page.locator(".wf-result").first
            numeric_result.filter(has_text="预期 4").wait_for()
            numeric_text = numeric_result.inner_text()
            assert "实际 3" in numeric_text and "BLOCK" in numeric_text
            print("Integer counterexample",numeric_text[:400])
            page.screenshot(path="work/generic-logic.png")
            sys.exit(0)
        click("仅检查语法")
        click("预览检查范围")
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").first.wait_for()
        click("返回测试方式")
        page.locator(".wf-tile").filter(has_text="性能测试").click()
        assert "性能测试" in field.input_value()
        field.fill("Local smoke")
        local_hits: list[str] = []

        class LoopbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                local_hits.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ready")

        with ThreadingHTTPServer(("127.0.0.1", 0), LoopbackHandler) as server:
            Thread(target=server.serve_forever,daemon=True).start()
            url=f"http://127.0.0.1:{server.server_port}/orders"
            page.locator(".wf-quick input").nth(0).fill(url)
            page.locator(".wf-quick input").nth(1).fill("ready")
            page.locator(".wf-quick select").first.select_option("quick")
            page.locator('.wf-quick input[type="number"]').nth(2).fill("500")
            assert field.input_value()=="Local smoke"
            users = page.locator('.wf-quick input[type="number"]').first
            users.fill("100")
            click("预览并执行")
            audit = page.locator(".wf-review")
            audit.get_by_text("本机快速测量支持 1–5",exact=False).wait_for()
            assert not local_hits and not audit.locator("input").count()
            assert "quick_run" not in operations
            audit.locator("header button").click()
            users.fill("1")
            page.screenshot(path="work/ux-quick.png")
            click("预览并执行")
            page.locator(".wf-review input").check()
            assert "Local smoke" in page.locator(".wf-review").inner_text()
            click("运行工作流")
            page.locator(".wf-result").filter(has_text="PASS").first.wait_for()
            assert operations.count("quick_run")==1 and local_hits
            server.shutdown()
        print("Blank canvas, loose input, session recovery, binding, Python only, naming, k6 OK")
        sys.exit(0)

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
              if(!j)nodes[0].inputs=[{kind:"samples",id:uid(),version:1,
                code:JSON.stringify([{input:100,expected:false},{input:101,expected:true}])}]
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
        frame=page.locator(".os-frame")
        frame.wait_for()
        assert frame.locator("button").count()==3
        page.locator(".os-theme select").select_option("system",force=True)
        page.wait_for_function("frameActions.includes('follow')")
        region=frame.locator(".os-drag-region")
        region.hover()
        page.mouse.down()
        page.mouse.move(500,25,steps=3)
        page.mouse.up()
        assert page.evaluate("frameActions.filter(a=>a==='drag').length===1")
        frame.locator(".os-drag-region").dblclick()
        frame.get_by_role("button",name="还原窗口").click()
        frame.get_by_role("button",name="最小化").click()
        frame.get_by_role("button",name="关闭窗口").click()
        actions=set(page.evaluate("frameActions"))
        assert {"maximize","minimize","close","state"}<=actions
        assert not {"system","integrate"} & actions
        page.emulate_media(reduced_motion="reduce")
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
            for width in (930,960,1366,1920):
                page.set_viewport_size(dict(width=width,height={930:650,960:570,1366:816,1920:1080}[width]))
                for theme in ("light","dark"):
                    page.locator(".os-theme select").select_option(theme,force=True)
                    page.locator(f'html[data-theme="{theme}"]').wait_for()
                    assert board.locator("h1").count()==1
                    assert not board.locator(".px-tabs").count()
                    assert board.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),(name,width)
                    assert page.locator(".os-main").evaluate(
                        "e=>e.scrollWidth<=e.clientWidth+1"
                    ), name
                    assert page.locator(".os-topbar").evaluate(
                        "e=>e.scrollWidth<=e.clientWidth+1"
                    ), (width, theme, "native title bar")
                    assert page.evaluate("frameActions.includes('"+theme+"')")
                    if width==1366 and theme=="dark":
                        page.screenshot(path=f"work/center-{center}.png",animations="disabled")
            if center=="assets":
                tree = board.get_by_role("navigation", name="资源目录")
                branches = tree.locator(".pc-branch")
                assert branches.count()==5
                branches.first.click()
                assert branches.first.get_attribute("aria-expanded")=="false"
                assert "订单管理系统" in board.locator(".lib-heading").inner_text()
                tree.get_by_label("全部展开").click()
                assert tree.locator(".pc-branch[aria-expanded=true]").count()==5
                tree.get_by_label("全部折叠").click()
                assert not tree.locator(".lib-branches").count()
                branches.first.click()
                branches.nth(1).click()
                tree.get_by_text("工作流版本",exact=True).first.click()
                board.locator(".lib-entry button").first.click()
                detail=board.locator(".lib-detail")
                detail.wait_for()
                assert detail.locator(".pc-mini").count()==1
                handle=board.get_by_role("separator",name="调整目录宽度")
                handle.press("ArrowRight")
                assert handle.get_attribute("aria-valuenow")=="276"
                splitter=board.get_by_role("separator",name="调整详情宽度")
                box=splitter.bounding_box()
                assert box
                page.mouse.move(box["x"]+5,box["y"]+60)
                page.mouse.down()
                page.mouse.move(box["x"]-25,box["y"]+60,steps=4)
                page.mouse.up()
                assert splitter.get_attribute("aria-valuenow")=="350"
                page.screenshot(path="work/ui40-versions.png",animations="disabled")
                detail.get_by_label("关闭详情").click()
                tree.get_by_text("输入快照",exact=True).first.click()
                board.locator(".lib-entry button").first.click()
                assert "false" in detail.locator(".lib-table").inner_text()
                assert detail.locator(".px-ref").count()==6
                for width in (930, 1280, 1550):
                    page.set_viewport_size(dict(width=width,height=830))
                    assert board.evaluate("e=>e.clientWidth>=e.scrollWidth-1")
                    assert detail.evaluate("e=>e.clientWidth>=e.scrollWidth-1")
                page.screenshot(path="work/ui40-snapshots.png",animations="disabled")
                detail.locator(".px-ref").filter(has_text="受阻").first.click()
                board.locator(".pc-head h1").filter(has_text="测试报告").wait_for()
                board.get_by_text("返回列表",exact=True).first.wait_for()
                navigate("测试资产")
                tree.get_by_text("输入快照",exact=True).first.click()
                board.locator(".lib-entry button").first.click()
                detail.locator(".px-ref").filter(has_text="已保存").first.click()
                board.locator(".pc-head h1").filter(has_text="测试任务").wait_for()
                board.get_by_text("返回列表",exact=True).first.wait_for()
                navigate("项目")
                navigate("测试资产")
                assert tree.locator(".pc-branch[aria-expanded=true]").count()==2
                assert handle.get_attribute("aria-valuenow")=="276"
                tree.get_by_text("项目笔记",exact=True).first.click()
                board.locator("textarea[name=notes]").fill("# Hello\n- Local note")
                board.locator("form .pc-seg").get_by_text("预览",exact=True).click()
                assert board.locator(".lib-markdown h3").inner_text()=="Hello"
                tree.locator(".lib-project-name").nth(1).click()
                assert "支付服务" in board.locator(".lib-heading").inner_text()
                assert "Local note" not in board.inner_text()
                print("Title controls, assets, references, resize and note preview OK")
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
                assert board.locator(".ds").evaluate(
                    "el=>el.clientWidth>600 && el.scrollWidth<=el.clientWidth+1"
                )
                for width in (930, 1366, 1920):
                    page.set_viewport_size(dict(width=width, height=840))
                    for theme in ("light", "dark"):
                        page.locator(".os-theme select").select_option(theme,force=True)
                        assert board.evaluate("""el=>{
                            const boxes=['.pc-head','.pc-detail > header','.ds','.ds > section',
                               '.px-trace'].map(k=>el.querySelector(k).getBoundingClientRect())
                            return boxes.every(b=>Math.abs(b.left-boxes[0].left)<1 &&
                                Math.abs(b.right-boxes[0].right)<1)
                        }"""), (width,theme)
                        if width==1920:
                            board.locator(".px-trace").evaluate(
                                """el=>{el.closest('.os-main').scrollTop+=
                                    el.getBoundingClientRect().top-innerHeight*.54}"""
                            )
                            page.screenshot(path=f"work/report-aligned-{theme}.png")
                page.locator(".os-main").evaluate("el=>el.scrollTop=0")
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
        original_cases = page.locator(".wf-review .wf-cases").inner_text()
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
        page.locator(".px-menu").get_by_text("全部项目",exact=True).click()
        page.locator(".os-decision[open] .decision-accept").click()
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
        modal=page.locator(".os-decision[open]")
        rename=board.get_by_role("button", name="重命名",exact=True).first
        for theme in ("light", "dark"):
            page.locator(".os-theme select").select_option(theme,force=True)
            rename.click()
            field_name=modal.get_by_label("项目名称",exact=False)
            assert field_name.input_value()=="ERP"
            assert field_name.evaluate("el=>el===document.activeElement")
            page.screenshot(path=f"work/project-rename-{theme}.png",animations="disabled")
            field_name.fill("  ")
            assert modal.locator(".decision-accept").is_disabled()
            page.keyboard.press("Escape")
            modal.wait_for(state="detached")
            assert rename.evaluate("el=>el===document.activeElement")
        rename.click()
        field_name.fill("ERP v2")
        field_name.press("Enter")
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
        click("归档项目")
        assert modal.get_attribute("data-danger") == "true"
        assert modal.locator(".decision-accept").evaluate(
            """el=>{const rgb=getComputedStyle(el).backgroundColor.match(/[0-9]+/g).map(Number)
                return rgb[0]>rgb[1] && rgb[0]>rgb[2]}"""
        )
        page.screenshot(path="work/project-archive.png",animations="disabled")
        modal.locator(".decision-cancel").click()
        click("归档项目")
        modal.locator(".decision-accept").click()
        archived = board.locator(".pc-project").filter(has_text=first_id[:8])
        archived.get_by_text("已归档", exact=False).first.wait_for()
        archived.locator(".pc-icon").click()
        click("恢复项目")
        page.keyboard.press("Escape")
        nav("测试报告")
        board.get_by_text("Payment review",exact=True).wait_for()
        if os.getenv("TESTOS_PREVIOUS_UI"):
            from check_previous import verify_previous

            verify_previous(page, desktop=True)
            page.reload()
            nav("测试报告")
            board.get_by_text("Payment review",exact=True).click()
            board.locator(".px-proof").filter(has_text="BLOCK").first.wait_for()
            assert logs()[0]["owner"]["id"] == first_id
            assert operations.count("suite") == 1
        nav("测试资产")
        directory = board.get_by_role("navigation", name="资源目录")
        directory.get_by_text("工作流版本",exact=True).click()
        board.locator(".pc-resources").get_by_text("Payment review",exact=True).first.wait_for()
        directory.get_by_text("测试对象",exact=True).click()
        asset = board.locator(".pc-resources .pc-note").filter(has_text="Checkout")
        asset.wait_for()
        assert str(samples / "project-example") in asset.inner_text()
        nav("新建测试")
        saved = page.locator(".wf-row").filter(has_text="Payment review").first
        assert first_id[:8] in saved.inner_text()
        saved.scroll_into_view_if_needed()
        page.screenshot(path="work/w4-reopen-version.png", animations="disabled")
        saved.click()
        assert page.evaluate(
            "sessionStorage.getItem('testos.project-index.1.desktop.selected')"
        ) == first_id
        page.locator(".project-methods").wait_for(timeout=25000)
        click("预览并执行")
        assert "Checkout" in page.locator(".wf-review").inner_text()
        assert page.locator(".wf-review .wf-cases").inner_text() == original_cases
        assert not page.locator(".wf-review input").first.is_checked()
        assert operations.count("suite") == 1
        page.locator(".wf-review header button").click()
        nav("测试任务")
        board.locator(".pc-task.pc-line .pc-ident").filter(has_text="Payment review").click()
        page.locator(".project-methods").wait_for(timeout=25000)
        click("预览并执行")
        assert page.locator(".wf-review .wf-cases").inner_text() == original_cases
        assert not page.locator(".wf-review input").first.is_checked()
        # Execute the explicitly approved same version. Compare stable bindings across
        # the rename, not the full run hash which includes the project display name.
        first_run = logs()[0]
        page.locator(".wf-review input").check()
        click("运行工作流")
        page.locator(".wf-result").filter(has_text="BLOCK").first.wait_for(timeout=45000)
        latest, earlier = logs()
        assert first_run == earlier and latest["id"] != earlier["id"]
        for binding_key in ("taskId", "versionId", "suiteId", "summary"):
            assert latest[binding_key] and latest[binding_key] == earlier[binding_key], binding_key
        assert latest["owner"]["targets"] == earlier["owner"]["targets"]
        assert latest["owner"]["id"] == earlier["owner"]["id"] == first_id
        # Simulate a checkout whose current suite differs from the original.
        original_log = logs()[0]
        page.evaluate("""() => {
            const invoke=window.send
            window.send=async req=>{
              const result=await invoke(req)
              if(req.op==="inspect" && req.review) result.suite.id="b".repeat(64)
              return result
            }
        }""")
        nav("问题中心")
        board.locator(".pc-problem").first.click()
        board.locator(".px-issue button").first.click()
        click("载入原计划复测")
        page.locator(".project-methods").wait_for(timeout=25000)
        click("预览并执行")
        assert "项目计划已变化" in page.locator(".wf-review").inner_text()
        page.screenshot(path="work/w4-version-mismatch.png", animations="disabled")
        assert not page.locator(".wf-review input").count()
        assert logs() == [original_log, first_run] and operations.count("suite") == 2
        page.locator(".flow-audit [data-code=PLAN_CHANGED]").click()
        page.locator(".wf-project-review [role=alert]").wait_for()
        click("运行已有测试")
        click("预览并执行")
        assert not page.locator(".wf-review input").first.is_checked()
        assert logs() == [original_log, first_run] and operations.count("suite") == 2
        print("Project identity, matching plan bindings, drift rejection and original failure OK")
        browser.close()
        sys.exit(0)
    if "--framework-only" in sys.argv:
        sample = os.getenv("TESTOS_FRAMEWORK_TRIAL")
        trial = Path(sample).resolve() if sample else Path(temp) / "JestProject"
        if not sample:
            (trial / "test").mkdir(parents=True)
            (trial / "package.json").write_text('{"scripts":{"test":"jest"}}')
            (trial / "test/helper.js").write_text("module.exports = 42")
            (trial / "test/cart.spec.js").write_text("it('cart',()=>expect(1).toBe(1))")
        page.set_default_timeout(25000)
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
        page.locator(".wf-tile").filter(has_text="代码测试").click()
        click("预览并执行")
        audit = page.locator(".flow-audit")
        audit.locator('[data-code="NO_PROJECT"]').click()
        panel = page.locator(".flow-inspector")
        panel.locator(".project-path").wait_for()
        assert "jest" in panel.inner_text() and "纳入回放 0" in panel.inner_text()
        assert not panel.get_by_text("运行已有测试", exact=True).count()
        assert "未匹配入口" in page.locator(".wf-node[data-kind=suite]").inner_text()
        for theme in ("dark", "light"):
            page.locator(".os-theme select").select_option(theme, force=True)
            page.locator(f'html[data-theme="{theme}"]').wait_for()
            page.screenshot(path=f"work/w4walk-framework-{theme}.png", animations="disabled")
        click("预览并执行")
        assert "node:test" in audit.inner_text() and "jest" in audit.inner_text()
        assert not page.locator(".wf-review input").count()
        assert "suite" not in operations
        print("Unsupported framework explained before execution, no runner started")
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
        # Keep the Node inventory pending until the independent Chromium check finishes.
        page.evaluate("""() => {
          const invoke = window.send
          window.send = req => req.action==="engine_list" && req.engine==="node"
            ? new Promise(resolve => {window.releaseInventory=()=>resolve(invoke(req))})
            : invoke(req)
        }""")
        page.locator(".os-rail").get_by_text("驱动中心",exact=True).click()
        page.wait_for_function("typeof window.releaseInventory==='function'")
        pw_row = page.locator("[data-engine=playwright]")
        k6_row = page.locator("[data-engine=k6]")
        pw_row.get_by_text("自检", exact=True).click()
        pw_row.get_by_text("就绪", exact=True).wait_for()
        assert page.get_by_text("安装驱动", exact=True).first.is_disabled()
        page.evaluate("window.releaseInventory()")
        click("安装驱动")
        k6_row.locator(".dc-manage").click()
        page.locator("#driver-tab-versions").click()
        click("安装并启用")
        page.locator(".os-decision[open] .decision-cancel").click()
        assert not (managed / "2.4.0").exists()
        click("安装并启用")
        page.locator(".os-decision[open] .decision-accept").click()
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
        page.locator(".os-decision[open] .decision-accept").click()
        click("卸载")
        page.locator(".os-decision[open] .decision-accept").click()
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
            page.locator(".os-intent-composer button[type=submit]").click()
            page.locator(".mission").wait_for()
            assert page.locator(".mission textarea").first.input_value() == goal
            assert not page.locator(".ui-studio,.wf-result,.wf-review").count()
            assert not set(operations).intersection(
                {"pick", "inspect", "suite", "ui_tour", "workspace_ask"}
            )
            page.locator(".os-brand").first.click()
            page.locator(".os-intent-composer").wait_for()
        page.locator(".os-intent-composer textarea").fill("代码审查")
        page.locator(".os-intent-composer button[type=submit]").click()
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel textarea").fill("只看语法")
        page.locator(".agent-controls select").first.select_option("draft")
        page.locator(".agent-controls + footer .button-primary").click()
        page.wait_for_function(
            """()=>document.querySelector('.mission textarea')?.value.includes('只看语法')"""
        )
        assert "代码审查" in page.locator(".mission textarea").input_value()
        click("请 AI 起草计划")
        page.locator(".manual-steps").wait_for()
        assert not page.locator(".wf-result,.wf-review").count()
        print("20 goals, follow-up and no-model fallback OK")
        sys.exit(0)
    if {"--evidence-only","--site-only","--extensions-only"} & set(sys.argv):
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
                if self.path=="/orders" and "--interactions" in sys.argv:
                    content = """<form><input required aria-label="Filter value"></form>
                        <button onclick="
                        if(++window.n===2){this.disabled=true;out.textContent='12'}
                        else out.textContent='11'">Step</button><script>window.n=0</script>
                        <output id="out">10</output>"""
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

        if "--extensions-only" in sys.argv:
            page.set_default_timeout(9000)
            rail = page.locator(".os-rail")
            market_page = page.locator("main .dc[data-page=extensions]")
            ext_dialog = market_page.locator(".ext-detail[open]")
            page.locator(".os-theme select").select_option("dark", force=True)
            page.locator('html[data-theme="dark"]').wait_for()
            accept = page.locator(".os-decision[open] .decision-accept")
            rail.get_by_text("扩展中心", exact=True).click()
            market_page.get_by_role("heading", name="扩展中心").wait_for()
            assert rail.locator(".active").inner_text().strip() == "扩展中心"
            assert not page.locator("dialog[open]").count()
            market_page.locator('[data-package="testos.quality"]').wait_for()
            offered = set(market_page.locator("[data-package]").evaluate_all(
                "items=>items.map(item=>item.dataset.package)"
            ))
            available = ("assert", "browser", "quality", "http", "data")
            assert offered == {"testos." + k for k in available}, offered
            selector = market_page.locator(".dc-tools select")
            selector.select_option("measure")
            assert market_page.locator(".dc-row").count() == 2
            selector.select_option("")
            market_page.get_by_role("searchbox").fill("Assertion")
            assert market_page.locator(".dc-row").count() == 1
            market_page.get_by_role("searchbox").fill("")
            for theme in ("dark", "light"):
                for width in (1366, 820, 390):
                    page.set_viewport_size(dict(width=width, height=740))
                    assert market_page.evaluate("""el=>el.scrollWidth<=el.clientWidth+1 &&
                        [...el.querySelectorAll('.dc-row,.dc-header,.dc-tools,.dc-tabs')]
                        .every(d=>d.clientWidth+1>=d.scrollWidth)"""), (theme, width)
                    if width == 1366:
                        page.screenshot(path=f"work/extensions-{theme}.png")
                    market_page.get_by_text("Browser Toolkit", exact=True).click()
                    assert ext_dialog.evaluate(
                        "d=>d.scrollWidth<=d.clientWidth+1 && "
                        "d.getBoundingClientRect().right<=innerWidth+1"
                    )
                    if width == 1366:
                        page.screenshot(path=f"work/extensions-drawer-{theme}.png")
                    page.keyboard.press("Escape")
                    ext_dialog.wait_for(state="detached")
                page.set_viewport_size(dict(width=1366, height=800))
                if theme == "dark":
                    page.keyboard.press("Escape")
                    page.locator(".os-theme select").select_option("light", force=True)
                    market_page.locator(".dc-tabs").wait_for()
            import hashlib

            def package(revision: str, invalid: bool = False) -> None:
                manifest = dict(
                    sdk=1,
                    id="local.demo",
                    version=revision,
                    name="Private example",
                    recipes=[
                        dict(id="dark", name="Dark mode", steps=[dict(op="browser", dark=True)])
                    ],
                )
                hashed = json.dumps(manifest, separators=(",", ":")).encode()
                checksum = hashlib.sha256(hashed).hexdigest()
                raw = json.dumps(dict(manifest=manifest, sha256="0" * 64 if invalid else checksum))
                market_page.locator("input[type=file]").set_input_files(
                    dict(name="pack.json", mimeType="application/json", buffer=raw.encode())
                )

            package("1.0.0", True)
            market_page.get_by_text("SHA-256 mismatch", exact=False).wait_for()
            package("1.0.0")
            ext_dialog.get_by_text("Private example", exact=True).wait_for()
            ext_dialog.get_by_text("安装", exact=True).click()
            accept.click()
            ext_dialog.get_by_text("停用", exact=True).wait_for()
            page.keyboard.press("Escape")
            package("1.1.0")
            ext_dialog.locator("article").get_by_text("更新", exact=True).click()
            accept.click()
            ext_dialog.get_by_text("切换版本 · 1.0.0").click()
            accept.click()
            ext_dialog.get_by_text("切换版本 · 1.1.0").wait_for()
            page.keyboard.press("Escape")
            market_page.get_by_text("探索市场", exact=True).click()
            market_page.get_by_text("Assertion Toolkit", exact=True).first.click()
            ext_dialog.get_by_text("安装", exact=True).click()
            page.locator(".decision-cancel").click()
            assert not ext_dialog.get_by_text("停用", exact=True).count()
            ext_dialog.get_by_text("安装", exact=True).click()
            accept.click()
            ext_dialog.get_by_text("停用", exact=True).click()
            accept.click()
            ext_dialog.get_by_text("启用", exact=True).click()
            accept.click()
            ext_dialog.get_by_text("提取已验证控件数", exact=True).last.wait_for()
            ext_dialog.locator(".ext-recipe").filter(has_text="提取已验证控件数").locator(
                "button"
            ).click()
            with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
                Thread(target=server.serve_forever, daemon=True).start()
                try:
                    page.locator(".flow-inspector input[type=url]").fill(
                        f"http://127.0.0.1:{server.server_port}/"
                    )
                    assert page.locator(".react-flow__node").count() == 3
                    page.locator(".react-flow__edge.evidence-edge").wait_for()
                    nodes_before = page.locator(".react-flow__node").evaluate_all(
                        "ns=>ns.map(n=>n.dataset.id).sort()"
                    )
                    edges_before = page.locator(".react-flow__edge").evaluate_all(
                        "es=>es.map(e=>e.dataset.id).sort()"
                    )
                    click("模板库")
                    page.locator(".flow-templates").get_by_text("浏览扩展模板", exact=True).click()
                    picker = page.locator("dialog.ext-detail[open]")
                    picker.get_by_label("选择扩展包").select_option("testos.assert")
                    picker.get_by_text("提取已验证控件数", exact=True).wait_for()
                    page.keyboard.press("Escape")
                    picker.wait_for(state="detached")
                    assert rail.locator(".active").get_by_text("新建测试", exact=True).count() == 1
                    page.locator(".react-flow__edge.evidence-edge").wait_for()
                    assert (
                        page.locator(".react-flow__node").evaluate_all(
                            "ns=>ns.map(n=>n.dataset.id).sort()"
                        )
                        == nodes_before
                    )
                    edges_after = page.locator(".react-flow__edge").evaluate_all(
                        "es=>es.map(e=>e.dataset.id).sort()"
                    )
                    assert edges_after == edges_before, (edges_after, edges_before)
                    assert (
                        page.locator(".flow-inspector input[type=url]").input_value()
                        == f"http://127.0.0.1:{server.server_port}/"
                    )
                    click("保存新版本")
                    page.locator(".notice button").first.click()
                    click("预览并执行")
                    review = page.locator(".wf-review")
                    assert not seen and not review.locator("input").is_checked()
                    review.locator("input").check()
                    click("运行工作流")
                    page.locator(".wf-result").filter(has_text="提取巡检指标").wait_for(
                        timeout=30000
                    )
                    page.locator(".test-start fieldset:not([disabled])").first.wait_for(
                        timeout=45000
                    )
                    proofs = page.evaluate("""()=>Object.keys(localStorage)
                        .filter(k=>k.endsWith('.proofs'))
                        .flatMap(k=>JSON.parse(localStorage[k]))""")
                    record = proofs[0]
                    assert seen and len(record["plan"]) == 3
                    ui, metric, _ = record["plan"]
                    result = record["items"][metric["id"]]
                    original = record["items"][ui["id"]]
                    assert "verdict" not in result and result["measurement"] == dict(
                        type="metric.v1",
                        field="verified",
                        value=original["output"]["verified"],
                        source=original["id"],
                        sha256=original["hash"],
                    ), record["items"]
                finally:
                    server.shutdown()
            rail.get_by_text("扩展中心", exact=True).click()
            market_page.get_by_text("Assertion Toolkit", exact=True).first.click()
            ext_dialog.get_by_text("卸载", exact=True).click()
            accept.click()
            ext_dialog.get_by_text("安装", exact=True).wait_for()
            page.keyboard.press("Escape")
            assert (
                page.evaluate("""()=>Object.keys(localStorage).filter(k=>k.endsWith('.proofs'))
                .flatMap(k=>JSON.parse(localStorage[k]))""")
                == proofs
            )
            market_page.locator(".dc-tabs").wait_for()
            assert not page.locator("dialog[open]").count()
            market_page.get_by_text("Data Toolkit", exact=True).first.click()
            ext_dialog.get_by_text("安装", exact=True).click()
            accept.click()
            ext_dialog.locator(".ext-recipe").filter(has_text="多页面数据巡检").locator(
                "button"
            ).click()
            page.locator(".flow-inspector .loose-form").wait_for()
            click("预览并执行")
            page.locator('.wf-review [data-code="INPUT"]').wait_for()
            page.locator(".wf-review header button").click()
            rail.get_by_text("测试资产", exact=True).click()
            if not page.locator(".ext-history").count():
                page.locator(".px-switch").click()
                page.locator(".px-menu button").filter(has_text=record["owner"]["id"][:8]).click()
            usage = page.locator(".ext-history")
            usage.locator("summary").click()
            assert "testos.assert" in usage.inner_text()
            assert "原模板未启用" in usage.inner_text()
            usage.get_by_text("最近一次",exact=True).click()
            page.locator(".px-trace").wait_for()
            print("Extensions, UI observations, lineage, preflight and history OK")
            sys.exit(0)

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
                    page.locator(".os-intent-composer button[type=submit]").click()
                    page.locator(".mission").wait_for()
                    assert not page.locator(".ui-studio").count()
                    if replay:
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
                page.locator(".agent-toggle").click()
                page.locator(".agent-panel").get_by_text("预览页面发现范围", exact=True).click()
                assert not seen
                page.locator(".os-decision[open] .decision-accept").click()
                choices = page.locator(".flow-candidates")
                choices.get_by_text("/orders", exact=True).wait_for(timeout=30000)
                assert "/orders" not in seen
                assert choices.locator("input:checked").count() == 0
                if "--interactions" in sys.argv:
                    paths=choices.locator(".wf-route-list")
                    paths.get_by_text("/ → /orders",exact=True).wait_for()
                    paths.get_by_text("加入路径",exact=True).click()
                    page.get_by_text("范围已改变，请重新发现页面与控件。").first.wait_for()
                    assert not choices.locator(".wf-discovered").count()
                    assert "/orders" not in seen
                    read_labels=page.locator(".wf-label-discovery input")
                    assert not read_labels.is_checked()
                    read_labels.check()
                    click("发现页面与控件")
                    page.locator(".os-decision[open] .decision-accept").click()
                    choices.locator(".wf-scope-choice").filter(
                        has_text="Filter value · /orders · #1"
                    ).wait_for(timeout=30000)
                    group = choices.locator(".wf-form-group").filter(has_text="表单 1")
                    group.wait_for()
                    for shade in ("dark","light"):
                        page.locator(".os-theme select").select_option(shade, force=True)
                        page.locator(f'html[data-theme="{shade}"]').wait_for()
                        group.scroll_into_view_if_needed()
                        assert choices.evaluate("el=>el.scrollWidth<=el.clientWidth+2")
                        page.screenshot(path=f"work/seq-forms-{shade}.png",animations="disabled")
                    choices.get_by_text("加入可逆检查",exact=False).first.click()
                    assert not choices.locator(".wf-click-options").count()
                    assert choices.locator('.wf-scope-choice[data-active="true"]').count() == 1
                    chosen = choices.locator(".wf-scope-choice").filter(has_text="Filter value")
                    chosen.locator("input[type=checkbox]").first.uncheck()
                    group.wait_for()
                    draft=choices.locator(".wf-draft-controls")
                    draft.locator("summary").click()
                    assert not read_labels.is_checked()
                    share=draft.locator(".wf-share-labels")
                    assert share.locator("input").count()==2
                    assert not share.locator("input:checked").count()
                    for prompt,reason in [
                        ("Ambiguous button","无法区分用途"),
                        ("Disabled button","禁用的控件"),
                        ("No action","没有可确认的操作"),
                    ]:
                        draft.locator("textarea").fill(prompt)
                        draft.get_by_text("起草交互顺序",exact=True).click()
                        page.locator(".os-decision[open] .decision-accept").click()
                        draft.get_by_role("status").filter(has_text=reason).wait_for()
                        assert not draft.get_by_text("采用顺序，继续配置",exact=True).count()
                        assert not choices.locator(".wf-click-options").count()
                    draft.locator("textarea").fill("Try the input then the button")
                    share.get_by_text("Step",exact=True).click()
                    assert share.locator("input:checked").count()==1
                    for skin in ("light","dark"):
                        page.locator(".os-theme select").select_option(skin,force=True)
                        page.locator(f'html[data-theme="{skin}"]').wait_for()
                        share.scroll_into_view_if_needed()
                        assert share.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                        page.screenshot(path=f"work/w4-labels-{skin}.png")
                    draft.get_by_text("起草交互顺序",exact=True).click()
                    decision=page.locator(".os-decision[open]")
                    decision.wait_for()
                    assert "Step" in decision.inner_text()
                    assert "Filter value" not in decision.inner_text()
                    page.keyboard.press("Escape")
                    decision.wait_for(state="hidden")
                    assert not draft.locator("ol").count()
                    draft.get_by_text("起草交互顺序",exact=True).click()
                    page.locator(".os-decision[open] .decision-accept").click()
                    draft.locator("ol").filter(has_text="Step").wait_for()
                    share.get_by_text("Step",exact=True).click()
                    assert not draft.locator("ol").count()
                    share.get_by_text("Step",exact=True).click()
                    draft.get_by_text("起草交互顺序",exact=True).click()
                    page.locator(".os-decision[open] .decision-accept").click()
                    draft.get_by_text("采用顺序，继续配置",exact=True).click()
                    fields=choices.locator(".wf-click-options")
                    fields.locator("select").first.select_option("2")
                    fields.locator("select").nth(1).select_option("disabled")
                    fields.locator(".wf-watch summary").click()
                    fields.locator(".wf-watch select").last.select_option("delta")
                    fields.locator(".wf-watch input").fill("2")
                    click("绑定结果")
                    choices.locator(".wf-action-order").last.locator("button").first.click()
                    assert "按钮" in choices.locator("[data-active=true]").first.inner_text()
                    choices.locator(".wf-action-order").first.locator("button").last.click()
                    for skin in ("light","dark"):
                        page.locator(".os-theme select").select_option(skin,force=True)
                        page.locator(f'html[data-theme="{skin}"]').wait_for()
                        fields.scroll_into_view_if_needed()
                        assert fields.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                        page.screenshot(path=f"work/w4-interactions-{skin}.png")
                    click("预览并执行")
                    review=page.locator(".wf-review")
                    assert "变化量等于 2" in review.inner_text()
                    assert "重新加载" in review.inner_text()
                    review.locator("input").check()
                    click("运行工作流")
                    page.locator(".test-start fieldset:not([disabled])").first.wait_for(
                        timeout=45000
                    )
                    results=page.locator(".wf-result").first.inner_text()
                    print(results[:550])
                    assert "已操作 2/2" in results and "新会话与初始页面一致" in results
                    assert "满足预期" in results
                    assert results.count("PASS")>=2 and seen.count("/orders")>=3
                    page.screenshot(path="work/w4-interactions-results.png")
                    proof_box=page.locator(".wf-result").first
                    details=proof_box.locator("details").filter(has_text="截图索引")
                    details.locator("summary").click()
                    proof_box.get_by_text("查看截图",exact=True).click()
                    visual=proof_box.locator(".visual-review")
                    analyze=visual.get_by_text("AI 视觉复核",exact=True)
                    analyze.click()
                    page.locator(".os-decision[open] .decision-cancel").click()
                    assert not visual_calls
                    analyze.click()
                    page.locator(".os-decision[open] .decision-accept").click()
                    visual.locator('[role=alert]').wait_for()
                    assert "Sample finding" not in visual.inner_text()
                    analyze.click()
                    page.locator(".os-decision[open] .decision-accept").click()
                    visual.get_by_text("Sample finding",exact=True).wait_for()
                    assert len(visual_calls)==2 and visual_calls[0]==visual_calls[1]
                    for skin in ("light","dark"):
                        page.locator(".os-theme select").select_option(skin,force=True)
                        page.locator(f'html[data-theme="{skin}"]').wait_for()
                        visual.scroll_into_view_if_needed()
                        assert visual.evaluate("e=>e.scrollWidth<=e.clientWidth+2")
                        page.screenshot(path=f"work/vision-panel-{skin}.png",animations="disabled")
                    proof_box.locator(".pc-images select").select_option(index=1)
                    assert not visual.count() and "OBSERVED" in proof_box.inner_text()
                    print("Visual preview, cancellation, mismatched hash, advice and reset OK")
                    sys.exit(0)
                choices.get_by_text("/orders", exact=True).click()
                page.get_by_text("范围已改变，请重新发现页面与控件。").first.wait_for()
                assert "/orders" not in seen
                click("发现页面与控件")
                page.locator(".os-decision[open] .decision-accept").click()
                choices.get_by_text("filters", exact=False).click(timeout=30000)
                assert choices.locator("input:checked").count() == 2
                panel = page.locator(".flow-inspector .input-editor")
                panel.locator(":scope > summary").click()
                panel.locator('input[name=value]').fill("REQ-023")
                panel.locator("textarea").fill("检查订单页面及筛选操作")
                panel.locator("form button").click()
                for kind in ("target", "dataset"):
                    panel.locator(f'[data-type={kind}]').click()
                    if kind=="dataset":
                        panel.get_by_label("导入路径文件").set_input_files(dict(
                            name="pages.json", mimeType="application/json",
                            buffer=b'[{"endpoint":"/orders","other":"UnusedCell"}]',
                        ))
                        panel.locator("[data-column=field]").select_option("0")
                        click("应用映射")
                        assert panel.locator('textarea[name=value]').input_value()=="/orders"
                    panel.locator("form button").click()
                assert page.locator(".in-source").count()==3
                click("添加验收断言")
                minimum = page.locator(".flow-inspector > .node-scroll > label input[type=number]")
                assert page.locator('.react-flow__edge.evidence-edge').count() == 1
                minimum.fill("1")
                click("节点库")
                page.locator(".in-option").filter(has_text="验收依据").click()
                page.locator(".in-source[data-loose=true]").wait_for()
                assert page.locator(".loose-form input").input_value()=="1"
                page.locator(".loose-form form button").click()
                assert page.locator(".in-source").count()==4
                assert page.locator('.react-flow__edge.input-edge').count()==4
                click("保存新版本")
                page.screenshot(path="work/w4-inputs.png",animations="disabled")
                execute_assertion("PASS")
                frozen = page.evaluate("""() => {
                    const run=JSON.parse(localStorage.getItem("desktop:local.proofs"))[0];
                    return [run.versionId,run.plan.flatMap(n=>n.inputs||[]).map(i=>i.kind)]
                }""")
                assert frozen[0] and set(frozen[1])=={"requirement","target","dataset","criterion"}
                assert "/orders" in seen
                assert "截图索引 · 2" in page.locator(".wf-result").first.inner_text()
                page.screenshot(path="work/flow-evidence.png")
                inspector=page.locator(".flow-inspector")
                inspector.get_by_text("执行记录",exact=True).click()
                assert "PASS" in inspector.inner_text() and "SHA-256" in inspector.inner_text()
                inspector.get_by_text("配置",exact=True).click()
                click("编辑验收依据")
                panel.locator("input[name=value]").fill("2")
                panel.locator("form button").click()
                execute_assertion("FAIL")
            finally:
                server.shutdown()
        page.locator(".flow-log header button").click()
        page.locator(".wf-node").first.locator(".wf-body").click()
        click("编辑共享目标")
        panel.locator("input[name=value]").fill("http://127.0.0.1:1/")
        panel.locator("form button").click()
        assert page.locator('.in-source[data-type=dataset][data-loose=true]').count()==1
        dataset = page.locator('.wf-node[data-kind=ui] [data-socket=dataset]')
        assert dataset.evaluate("n=>n.parentElement.dataset.bound") == "false"
        assert not page.locator(".flow-candidates input:checked").count()
        execute_assertion("INCONCLUSIVE")
        page.locator(".os-rail").get_by_text("测试报告",exact=True).click()
        page.locator(".pc-summary .pc-ident").first.click()
        page.locator(".px-proof .pc-images button").first.click()
        page.locator(".pc-images img").first.wait_for()
        assert page.locator(".pc-images img").first.evaluate(
            "async e=>{await e.decode();return e.naturalWidth>0}"
        )
        page.locator(".ds-line").first.click()
        focus = page.locator(".ev-media .pc-images")
        focus.get_by_role("button", name="查看截图").click()
        page.get_by_role("button", name="固定对照画面").click()
        assert page.locator(".ev-pair figure img").evaluate("img=>img.naturalWidth>0")
        page.get_by_role("button", name="取消对照").click()
        assert not page.locator(".ev-pair").count()
        print("Discovery, consent, assertions, missing data and original screenshot OK")
        sys.exit(0)

    if "--ownership-only" in sys.argv:
        page.evaluate("""() => {
          const url="http://127.0.0.1:1/";
          const projects=["alpha","beta"].map(id=>({
            id,name:"Same",workspace:"local",targets:[
              {id:id+"1",kind:"web",value:url,name:"Main",environment:"local"},
              {id:id+"2",kind:"web",value:url+id,name:"Service",environment:"local"}
            ]
          }));
          localStorage.setItem("testos.project-index.1.desktop",
            JSON.stringify({version:1,assigned:{},reviewed:{},projects}));
        }""")
        page.reload()
        page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
        for suffix in ("", "alpha", "alpha"):
            click("自定义工作流")
            page.locator(".wf-layout input[type=url]").fill("http://127.0.0.1:1/"+suffix)
            if not suffix:
                click("预览并执行")
                review=page.locator(".wf-review")
                assert "请选择所属项目" in review.inner_text()
                assert not review.locator("input[type=checkbox]").count()
                review.locator("header button").click()
                click("保存新版本")
                assert not page.evaluate("localStorage.getItem('desktop:local.flows')")
                page.locator(".wf-project-fields select").select_option("beta")
            else:
                assert "Same" in page.locator(".wf-project-badge").inner_text()
            click("保存新版本")
            click("返回测试方式")
        assert page.evaluate("""() => {
            const [v,u,w]=JSON.parse(localStorage.getItem("desktop:local.flows"));
            return w.owner.id==="beta" && w.owner.targets[0].id==="beta1" &&
              u.owner.id==="alpha" && u.owner.targets[0].id==="alpha2" &&
              v.owner.id==="alpha" && v.name===u.name+" (2)" && v.taskId!==u.taskId
        }""")
        print("Ambiguous target blocked, explicit assignment and exact multi-target match OK")
        sys.exit(0)

    if "--model-only" in sys.argv:
        rail = page.locator(".os-rail")
        rail.get_by_text("新建测试",exact=True).click()
        click("自定义工作流")
        page.locator(".wf-project-badge").click()
        page.locator(".wf-project-fields input").fill("Studio")
        page.locator(".wf-actions input").fill("Smoke")
        assert not page.evaluate("localStorage.getItem('testos.project-index.1.desktop')")
        page.reload()
        rail.get_by_text("新建测试",exact=True).click()
        page.locator(".wf-resume summary").click()
        page.locator(".wf-resume button").filter(has_text="Smoke").click()
        assert "Studio" in page.locator(".wf-project-badge").inner_text()
        click("离线故障样例")
        click("预览并执行")
        assert "Studio" in page.locator(".wf-review").inner_text()
        assert not page.evaluate("localStorage.getItem('testos.project-index.1.desktop')")
        page.locator(".wf-review input[type=checkbox]").check()
        click("运行工作流")
        page.locator(".wf-result").first.wait_for()
        click("保存新版本")
        click("预览并执行")
        page.locator(".wf-review input[type=checkbox]").check()
        click("运行工作流")
        # Both loopback browser jobs must have a stored terminal result for each step.
        page.wait_for_function("""() => {
          const rows=JSON.parse(localStorage.getItem("desktop:local.proofs")||"[]")
          return rows.length===2 && rows.every(r=>Object.keys(r.labels).length>0 &&
            Object.keys(r.labels).every(id=>
              ["done","blocked","skipped","review"].includes(r.items[id]?.state)))
        }""", timeout=30000)
        assert page.evaluate("""() => {
          const [a,b]=JSON.parse(localStorage.getItem("desktop:local.proofs"))
          const [v]=JSON.parse(localStorage.getItem("desktop:local.flows"))
          const ps=JSON.parse(localStorage.getItem("testos.project-index.1.desktop")).projects
          return a.id!==b.id && a.taskId===b.taskId && a.taskId===v.taskId && a.versionId===v.id &&
            a.taskName==="Smoke" && b.taskName==="Smoke" &&
            ps.length===1 && ps[0].name==="Studio" &&
            [a,b,v].every(r=>r.owner.id===ps[0].id)
        }""")
        page.locator(".wf-project-badge").click()
        assert page.locator(".wf-project-fields select").is_disabled()
        click("返回测试方式")
        click("自定义工作流")
        page.locator(".wf-project-badge").click()
        page.locator(".wf-project-fields select").select_option(index=0)
        click("保存新版本")
        assert page.evaluate("""() => {
          const [a,b]=JSON.parse(localStorage.getItem("desktop:local.flows"))
          return a.taskId!==b.taskId && !!a.name && a.owner.id===b.owner.id
        }""")
        for label in ("项目","测试任务","执行中心","测试资产","问题中心","测试报告"):
            rail.get_by_text(label,exact=True).click()
            page.locator(".pc-head h1").filter(has_text=label).wait_for()
            assert not page.locator(".pc").get_by_text("临时测试",exact=False).count()
            assert not page.locator(".pc").get_by_text("未归档",exact=False).count()
        print("Draft, auto project, one task / two runs, second task and six scoped pages OK")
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
            delete version.owner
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
        page.locator(".os-rail").get_by_text("项目",exact=True).click()
        page.locator(".pc-unowned > summary").click()
        original=page.evaluate("localStorage.getItem('desktop:local.proofs')")
        select=page.locator(".pc-unowned .px-row select")
        assert select.count()==2
        for _ in range(2):
            select.first.select_option(index=1)
            page.locator(".os-decision[open] .decision-accept").click()
        assert not select.count()
        assignments=page.evaluate(
            "JSON.parse(localStorage.getItem('testos.project-index.1.desktop')).assigned"
        )
        assert len(assignments)>=2
        assert original==page.evaluate("localStorage.getItem('desktop:local.proofs')")
        page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
        page.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
        assert "ORIGINAL FAIL" in page.locator(".wf-result").first.inner_text()
        page.locator(".wf-row").first.click()
        click("预览并执行")
        assert "旧版已停用" in page.locator(".wf-review").inner_text()
        assert not page.locator(".wf-review input").count()
        page.locator(".wf-review header button").click()
        for yes in (False,True):
            click("确认迁移")
            action=".decision-accept" if yes else ".decision-cancel"
            page.locator(".os-decision[open]").locator(action).click()
            assert page.evaluate("k=>localStorage.getItem(k+'ui')",key) == (None if yes else "1")
            assert page.evaluate("k=>localStorage.getItem(k+'suite')",key) == "1"
        click("离线故障样例")
        click("预览并执行")
        assert page.get_by_text("运行工作流", exact=True).is_disabled()
        assert not page.locator(".wf-result").count()
        page.evaluate("""() => {
            for (const suffix of [".flows",".proofs"]) {
              const key=Object.keys(localStorage).find(k=>k.endsWith(suffix))
              const records=JSON.parse(localStorage.getItem(key))
              localStorage.setItem(key,JSON.stringify([null,{id:"damaged"},...records]))
            }
        }""")
        page.reload()
        page.locator(".os-rail").get_by_text("新建测试",exact=True).click()
        page.get_by_text("部分本地记录无法读取，已保留原数据。",exact=True).wait_for()
        page.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
        assert "ORIGINAL FAIL" in page.locator(".wf-result").first.inner_text()
        page.locator(".wf-row").first.click()
        click("保存新版本")
        assert page.evaluate("""() => {
          const key=Object.keys(localStorage).find(k=>k.endsWith(".flows"))
          const records=JSON.parse(localStorage.getItem(key))
          return records.length===4 && records[1]===null && records[2].id==="damaged"
        }""")
        print("Legacy stop, cancel, isolated migration, damaged neighbors and fresh approval OK")
        sys.exit(0)

    if "--review-only" in sys.argv:
        page.locator(".os-intent-composer textarea").fill("代码审查")
        page.locator(".os-intent-composer button[type=submit]").click()
        page.locator(".mission").wait_for()
        assert not page.locator(".mission .wf-box").count()
        if replay:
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
        click("步骤")
        recorded = page.locator(".flow-list .step-record").first
        assert recorded.locator(".step-status").inner_text()=="BLOCK"
        recorded.locator(".step-evidence").click()
        page.locator(".flow-inspector").get_by_text("BLOCK",exact=False).first.wait_for()
        click("画布")
        page.locator(".flow-dock button").last.click()
        suite_result.get_by_text("查看节点证据",exact=True).click()
        page.locator(".flow-inspector").get_by_text("BLOCK",exact=False).first.wait_for()
        page.locator(".agent-toggle").click()
        page.locator(".agent-panel").get_by_text("预览完整复测",exact=True).click()
        review = page.locator(".wf-review")
        review.locator(".wf-retest").wait_for()
        assert not review.locator("input[type=checkbox]").is_checked()
        review.locator("input[type=checkbox]").check()
        click("运行工作流")
        page.locator(".test-start fieldset:not([disabled])").first.wait_for(timeout=60000)
        assert page.evaluate("""() => {
            const key=Object.keys(localStorage).find(k=>k.endsWith(".proofs"))
            const [now,old]=JSON.parse(localStorage.getItem(key))
            return now.id!==old.id && now.retestOf===old.id && now.digest===old.digest &&
                [now,old].every(r=>!r.debug && Object.values(r.items).some(i=>i.business==="BLOCK"))
        }""")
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
            page.locator(".agent-controls select").first.select_option("draft")
            page.locator(".agent-controls + footer .button-primary").click()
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
                if "Plain request" in received[-1]["messages"][-1]["content"]:
                    reply = json.dumps({"answer": "Text only", "sources": [], "next": "Review"})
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
                page.locator(".os-rail").get_by_text("扩展中心", exact=True).click()
                page.locator(".ext-center .dc-list").get_by_text(
                    "Browser Toolkit", exact=True
                ).click()
                ext_dialog = page.locator(".ext-detail[open]")
                ext_dialog.get_by_text("安装",exact=True).click()
                page.locator(".decision-accept").click()
                ext_dialog.get_by_text("停用",exact=True).wait_for()
                page.keyboard.press("Escape")
                assert assistant.is_visible()
                page.locator(".agent-toggle").click()
                page.locator(".os-rail").get_by_text("项目", exact=True).click()
                click("打开项目")
                page.locator(".suite-plan").wait_for(timeout=20000)
                page.locator(".agent-toggle").click()
                assistant.locator(".agent-local").click()
                assistant.locator(".agent-data").get_by_text("pytest", exact=False).first.wait_for()
                assistant.locator("textarea").fill("Explain this plan")
                assistant.get_by_label("附上页面摘要").check()
                click("预览问题")
                assistant.locator(".agent-preview").wait_for(timeout=15000)
                assert not received
                click("确认发送")
                assistant.get_by_text("Fixture response").wait_for(timeout=15000)
                assert len(received) == 1
                assert "project-example" not in str(received)
                assert "pytest" in str(received)
                assert "Local templates" in str(received)
                assert "Browser Toolkit" not in str(received)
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
                assistant.locator("textarea").fill("Plain request")
                assistant.get_by_text("发送",exact=True).click()
                assistant.get_by_text("Text only",exact=True).wait_for(timeout=15000)
                assert len(received)==2 and not assistant.locator(".agent-preview").count()
                assert "Local templates" not in str(received[-1])
                assistant.locator("textarea").fill("检查网站布局")
                assistant.locator(".agent-controls select").first.select_option("model")
                assistant.locator(".agent-controls + footer .button-primary").click()
                planned = page.locator("main").get_by_text("Planner fixture", exact=True)
                planned.wait_for(timeout=18000)
                matches=page.locator(".ext-menu").filter(has_text="匹配模板")
                matches.locator("summary").click()
                matches.get_by_text("窄屏适配检查",exact=False).first.wait_for()
                assert "代码与页面联合检查" not in matches.inner_text()
                matches.locator("summary").click()
                assert len(received) == 3 and "project-example" not in str(received)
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
        sx, sy = port_box["x"] + 7, port_box["y"] + 7
        move_between(sx, sy, dest["x"] + 9, dest["y"] + 9)
        assert screen.locator(".react-flow__edge").count() == 0
        click("撤销")
        move_between(sx, sy, ox, oy)
        page.locator(".flow-library").get_by_text("UI 自动巡检", exact=True).click()
        page.wait_for_function("document.querySelectorAll('.react-flow__edge').length===3")
        assert nodes.count() == 3 and screen.locator(".react-flow__edge").count() == 3
        click("撤销")
        page.mouse.dblclick(ox, oy)
        page.get_by_placeholder("搜索节点或驱动").fill("Playwright")
        page.get_by_placeholder("搜索节点或驱动").press("Enter")
        page.wait_for_function("document.querySelectorAll('.react-flow__edge').length===2")
        assert nodes.count() == 3 and screen.locator(".react-flow__edge").count() == 2
        click("撤销")
        view = surface.locator(".react-flow__viewport")
        transform = view.evaluate("el=>el.style.transform")
        click("步骤")
        assert page.locator(".flow-list .wf-row").count() == 2
        assert not surface.is_visible() and surface.evaluate("el=>el.inert")
        assert surface.evaluate("el=>getComputedStyle(el).opacity==='0'")
        page.locator(".flow-list .step-chip").first.click()
        assert "UI 自动巡检" in props.locator(".node-header").inner_text()
        click("画布")
        assert view.evaluate("el=>el.style.transform")==transform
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
        assert nodes.first.evaluate(
            "n=>new DOMMatrix(getComputedStyle(n.closest('.react-flow__node')).transform).m42<0"
        )
        click("保存新版本")
        page.locator(".notice button").click()
        click("模板库")
        templates = page.locator(".flow-templates")
        templates.get_by_text("我的模板", exact=True).click()
        templates.get_by_text("插入结构", exact=True).first.click()
        assert page.locator(".wf-node[data-kind=ui]").count() == 2
        assert not page.locator(".flow-inspector input[type=url]").input_value()
        assert not page.locator(".wf-review").count()
        click("撤销")
        click("模板库")
        templates.get_by_text("我的模板", exact=True).click()
        templates.get_by_text("连同配置插入", exact=True).first.click()
        assert page.locator(".flow-inspector input[type=url]").input_value()=="http://127.0.0.1:1/"
        page.wait_for_function("document.querySelectorAll('.react-flow__edge').length===2")
        assert nodes.count() == 3 and screen.locator(".react-flow__edge").count() == 2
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
                    click("安装并启用")
                    page.locator(".os-decision[open] .decision-accept").click()
                    page.get_by_text("已启用托管版本", exact=False).wait_for()
                page.keyboard.press("Escape")
                page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
                click("自定义工作流")
                page.locator(".wf-layout input[type=url]").fill(
                    f"http://127.0.0.1:{server.server_port}/"
                )
                if resources:
                    click("发现页面与控件")
                    page.locator(".os-decision[open] .decision-accept").click()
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
                assert page.evaluate("""() => {
                  const [v]=JSON.parse(localStorage.getItem("desktop:local.flows"))
                  return v.name && v.taskId &&
                    localStorage.getItem("desktop:local.background-project")===v.owner.id
                }""")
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
    click("一键测试项目")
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
    click_history = page.locator(".pc-unowned > summary")
    click_history.click()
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
    click("一键测试项目")
    page.get_by_role("dialog").get_by_text("确认执行", exact=True).wait_for()
    page.keyboard.press("Escape")
    click("首页")
    teams = "--teams" in sys.argv
    if teams:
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
    else:
        assert not page.locator(".syncbutton, .space-switch").count()
        assert "团队" not in page.locator("body").inner_text()
    page.keyboard.press("Control+k")
    page.locator(".os-launch-grid").wait_for()
    page.keyboard.press("Escape")
    click("一键测试项目")
    page.get_by_role("dialog").get_by_text("确认执行", exact=True).wait_for()
    page.keyboard.press("Escape")
    click("首页")
    click("打开项目")
    page.locator(".pc-drawer .suite-plan").wait_for(timeout=20000)
    page.keyboard.press("Escape")
    page.locator(".os-rail").get_by_text("测试资产", exact=True).click()
    page.get_by_text("从当前目录创建项目",exact=False).first.click()
    page.locator(".pc-library nav").get_by_text("候选需求",exact=True).click()
    assert page.get_by_text("管理团队需求、用例与数据").is_visible() == teams
    page.locator(".os-rail").get_by_text("驱动中心", exact=True).click()
    page.locator(".dc").first.wait_for()
    assert page.get_by_text("团队驱动",exact=True).is_visible() == teams
    inspect_ui()
    click("首页")
    click("打开项目")
    page.locator(".pc-drawer .suite-plan").wait_for(timeout=20000)
    click("审查并运行")
    click("确认执行")
    page.get_by_text("等待修复并复测", exact=False).wait_for(timeout=30000)
    page.get_by_text("AI 诊断", exact=False).first.wait_for()
    assert page.locator(".ev").evaluate("""e=>e.getBoundingClientRect().right <=
        document.querySelector('.ws-assistant').getBoundingClientRect().left+1""")
    page.screenshot(path="work/evidence.png")
    click("测试计划")
    page.get_by_text("test_retry.py", exact=True).wait_for()
    click("运行报告")
    report_body = page.locator(".ws-content")
    report_body.locator(".ws-case-report").get_by_text("test_retry.py", exact=True).wait_for()
    report_body.locator(".ws-measures dd").first.wait_for()
    assert report_body.locator("article.ds > section").count()==8
    assert report_body.locator(".ds-stats button").all_text_contents()[2].startswith("1")
    with page.expect_download() as download:
        report_body.get_by_text("HTML",exact=True).click()
    html = download.value.path().read_text(encoding="utf-8")
    assert html.count("<h2>")==8 and "test_retry.py" in html and "<script" not in html
    print_check = browser.new_page()
    print_check.set_content(html)
    pdf = print_check.pdf(format="A4", print_background=True)
    assert pdf.startswith(b"%PDF")
    Path("work/w4-standard-sample.pdf").write_bytes(pdf)
    Path("work/w4-standard-sample.html").write_text(html, encoding="utf-8")
    print_check.close()

    page.locator(".ds-line").filter(has_text="test_retry.py").click()
    page.locator(".ev-list .selected").filter(has_text="test_retry.py").wait_for()
    page.locator(".ev-list button").filter(has_text="test_normal.py").click()
    assert "test_normal.py" in page.locator(".ev-view").inner_text()
    page.locator(".ev-bottom button").last.click()
    assert "test_normal.py" in page.locator(".ev-bottom pre").inner_text()
    page.locator(".ev-view").get_by_role("button", name="全屏", exact=True).click()
    page.locator(".ev-dialog[open]").wait_for()
    page.keyboard.press("Escape")
    click("运行报告")
    raw = report_body.get_by_text("完整报告", exact=True).locator("..")
    assert not raw.locator("pre").is_visible()
    raw.locator("summary").click()
    raw.locator("pre").wait_for()
    assert "test_retry.py" in raw.locator("pre").inner_text()
    click("检查与证据")
    click("首页")
    probe_pick = True
    click("打开项目")
    click("静态变异")
    page.get_by_text("完整报告").wait_for()
    click("首页")
    page.locator(".os-intent-composer textarea").fill("threshold 10")
    click("开始编辑")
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
    click_history.click()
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
