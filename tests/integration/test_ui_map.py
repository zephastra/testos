"""Local HTTP, evidence integrity and agent handoff without calling a model."""

import asyncio
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
from testos_cli.main import app
from testos_cli.mcp_server import create_server
from testos_cli.ui_client import dispatch
from testos_cli.ui_connect import server as pairing
from testos_cli.ui_map import load_map, propose
from testos_cli.ui_tour import execute, pin_map, signature
from testos_gui.tour import Tour
from typer.testing import CliRunner


def test_controls_are_drafts_and_cannot_choose_unseen_actions():
    from testos_cli.ui_vision import control_order, control_summary

    controls = control_summary(
        [
            dict(page=i, type=kind, disabled=False)
            for i, kind in enumerate(["number", "range", "length", "tab"])
        ]
    )
    assert control_order({"order": [1, 3]}, controls) == [1, 3]
    for invalid in ([-1], [4], [0, 0], [True]):
        with pytest.raises(ValueError):
            control_order({"order": invalid}, controls)
    with pytest.raises(ValueError):
        control_summary([{**controls[0], "value": "private"}])


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium")
def test_local_map_roundtrip(tmp_path):
    hits = []
    html = {
        "/": '<a href="/sub">Link</a><input type="number" min="0" max="2">',
        "/sub": "<input type=search><button onclick=\"fetch('/write',{method:'POST'})\">X</button>",
    }

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html[self.path].encode())

        def do_POST(self):
            hits.append("write")
            self.send_error(405)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        origin = f"http://127.0.0.1:{server.server_port}"
        root = tmp_path / "artifacts"
        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        req = dict(url=origin + "/", explore="state-v1", action="preview")
        runner = CliRunner()
        args = ["ui-tour", "--explore", origin + "/"]
        preview_cli = runner.invoke(app, args)
        assert preview_cli.exit_code == 0, preview_cli.output
        assert "--approve" in preview_cli.output and "state-v1" in preview_cli.output
        assert runner.invoke(app, args + ["--approve", "0" * 64]).exit_code == 2
        assert runner.invoke(app, args + ["--sample", "clean"]).exit_code == 2
        remote = runner.invoke(app, ["ui-tour", "--explore", "https://example.invalid"])
        assert remote.exit_code == 2
        preview = dispatch(root, req)
        assert hits == []
        assert preview["plan"]["runtime"]
        assert preview["digest"] in preview_cli.output
        web = "http://localhost:3001"
        headers = {"Origin": web, "Authorization": "Bearer fixture"}
        with pairing(web, "fixture", tmp_path / "paired", 0) as srv:
            transport = Thread(target=srv.serve_forever, daemon=True)
            transport.start()
            try:
                target = f"http://127.0.0.1:{srv.server_port}/tour"
                with httpx.Client(trust_env=False, headers=headers, timeout=45) as client:
                    ticket = client.post(target, json=req).json()
                    assert ticket["digest"] == preview["digest"] and not hits
                    discovery = dict(
                        req, ticket=ticket["ticket"], action="discover", approved=ticket["digest"]
                    )
                    paired = client.post(target, json=discovery).json()
                    assert paired["report"]["state_map"]["counts"]["states"] == 1
                    assert paired["report"]["coverage"]["verified"] == 0
                    assert client.post(target, json=discovery).status_code == 403
                    assert hits == ["/"]
                    hits.clear()
            finally:
                srv.shutdown()
                transport.join(3)
        with pytest.raises(ValueError):
            dispatch(
                root,
                dict(
                    req,
                    action="discover",
                    approved=preview["digest"],
                    pages=["/sub"],
                    ticket=preview["ticket"],
                ),
            )
        assert not hits
        result = dispatch(
            root, dict(req, action="discover", approved=preview["digest"], ticket=preview["ticket"])
        )
        assert hits == ["/"]
        plan, data = load_map(root / preview["ticket"], result["sha"])
        expanded, _ = propose(plan, data, "pages")
        assert expanded.pages == ["/", "/sub"] and not expanded.toggles and hits == ["/"]
        cli = CliRunner()
        folder, first, sha = execute(expanded, root, "")
        out = tmp_path / "checks.json"
        args = ["ui-map", str(folder), "--sha", sha, "--draft", str(out)]
        assert cli.invoke(app, args).exit_code == 0
        assert cli.invoke(app, args).exit_code == 2
        checks = Tour.model_validate_json(out.read_bytes())
        assert [op.kind for op in checks.toggles] == ["number", "search"]
        assert signature(checks, False) != signature(expanded, False)
        assert hits == ["/", "/", "/sub"]
        successful, good, _ = execute(checks, root, "")
        page = (successful / "report.html").read_text(encoding="utf8")
        assert 'href="#chromium-desktop-light-p0"' in page
        assert "低于最小值 ✓" in page and "操作前 → 观察时 → 操作后" in page
        assert good["coverage"]["verified"] == 2 and good["status"] == "OBSERVED"
        assert good["state_map"]["counts"]["transitions"] == 2
        html["/sub"] += "<input type=checkbox>"
        current, _, newsha = execute(expanded, root, "")
        args = [
            "ui-map",
            str(current),
            "--sha",
            newsha,
            "--previous",
            str(folder),
            "--previous-sha",
            sha,
            "--mode",
            "changed",
            "--draft",
            str(tmp_path / "updated.json"),
        ]
        diff = cli.invoke(app, args)
        assert diff.exit_code == 0, diff.output
        assert json.loads(diff.output)["delta"]["changed"] == ["chromium-desktop-light-p1"]
        assert json.loads(diff.output)["draft"]["checks"] == 2
        assert "ui.map/1" in (current / "tour.json").read_text(encoding="utf8")
        assert "界面状态地图" in (current / "report.html").read_text(encoding="utf8")
        assert "PRIVATE" not in (current / "agent.json").read_text(encoding="utf8")
        tampered = checks.model_copy(update={"runtime": "0" * 64})
        with pytest.raises(ValueError):
            pin_map(tampered)
        button = json.loads(first["runs"][0]["nodes"][1]["state"]["candidates"][1])
        restricted = Tour.model_validate(dict(expanded.model_dump(), toggles=[button]))
        _, blocked, _ = execute(restricted, root, "")
        assert "write" not in hits and blocked["status"] == "INCOMPLETE"
        assert blocked["coverage"]["verified"] == 0
        pytest.importorskip("mcp")
        agent = create_server(
            project=tmp_path, local_only=True, measurement=f"ui:{folder.name}:{sha}"
        )
        assert [t.name for t in asyncio.run(agent.list_tools())] == ["get_ui_map"]
        _, report = asyncio.run(agent.call_tool("get_ui_map", {}))
        assert report["coverage"]["verified"] == 0 and report["release"] == "UNDECIDED"
        assert "127.0.0.1" not in str(report) and "/sub" not in str(report)
        (folder / "tour.json").write_bytes(b"{}")
        _, report = asyncio.run(agent.call_tool("get_ui_map", {}))
        assert report == {"status": "INCOMPLETE", "release": "UNDECIDED"}
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_anonymous_accessibility_details_are_bounded_and_support_old_evidence():
    from testos_cli.ui_report import accessibility_summary

    raw = dict(violations=[["label", 1]], incomplete=0)
    node = dict(key="chromium-desktop-light-p0", state=dict(axe=raw), gaps=[], navigation="loaded")
    data = dict(runs=[dict(nodes=[node])], coverage={"registered": 1})
    assert accessibility_summary(data)["issues"][0]["targets"] == []
    many = [dict(node, key=f"chromium-desktop-light-p{i}") for i in range(35)]
    details = accessibility_summary(dict(runs=[dict(nodes=many)], coverage={"registered": 35}))
    assert len(details["issues"]) == 32 and details["omitted_issue_views"] == 3
    good = dict(rule="label", tag="input", ordinal=0)
    for target in (
        dict(good, tag="private"),
        dict(good, ordinal=True),
        dict(good, ordinal=-1),
        dict(good, rule="image-alt"),
        dict(good, selector="private"),
    ):
        raw["targets"] = [target]
        with pytest.raises(ValueError):
            accessibility_summary(data)
    raw["targets"] = [good, good]
    with pytest.raises(ValueError):
        accessibility_summary(data)
    node["state"].clear()
    with pytest.raises(ValueError):
        accessibility_summary(data)
    node["gaps"] = ["axe_unavailable"]
    assert accessibility_summary(data)["missing_views"] == 1
    assert accessibility_summary(data)["gaps"] == {"axe_unavailable": 1}


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium")
def test_black_box_accessibility_replay_and_local_handoff(tmp_path, monkeypatch):
    from testos_gui.tour import DEFAULT_AXE

    if not Path(os.getenv("TESTOS_AXE_PATH", DEFAULT_AXE)).is_file():
        pytest.skip("requires pinned axe-core")
    pytest.importorskip("mcp")
    hits = []
    body = '<input type=hidden><input id="PRIVATE" value="PRIVATE"><button></button>'

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f'<form method="post">{body}</form>'.encode())

        def do_POST(self):
            hits.append("write")
            self.send_error(405)

    root = tmp_path / "artifacts"
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    site = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    thread = Thread(target=site.serve_forever, daemon=True)
    thread.start()
    try:
        cli = CliRunner()
        base = ["ui-tour", "--explore", f"http://127.0.0.1:{site.server_port}/"]
        args = [*base, "--accessibility", "--evidence-dir", str(root)]
        preview = cli.invoke(app, args)
        assert preview.exit_code == 0 and '"axe": true' in preview.output
        approval = preview.output.split("--approve ")[-1].strip()
        assert cli.invoke(app, [*base, "--approve", approval]).exit_code == 2
        assert hits == []
        args.extend(["--approve", approval])
        before = cli.invoke(app, args)
        assert before.exit_code == 1, before.output
        (folder,) = root.glob("tour-*")
        sha = before.output.split("SHA256 ")[1].split()[0]
        result = cli.invoke(app, ["ui-map", str(folder), "--sha", sha])
        assert result.exit_code == 0, result.output
        summary = json.loads(result.output)
        details = summary["accessibility"]
        (issue,) = details["issues"]
        assert issue["violations"] == {"label": 1, "button-name": 1}
        assert dict(rule="label", tag="input", ordinal=0) in issue["targets"]
        assert dict(rule="button-name", tag="button", ordinal=0) in issue["targets"]
        report = (folder / "report.html").read_text(encoding="utf8")
        assert "input 第 1 个" in report and "button 第 1 个" in report and "PRIVATE" not in report
        assert json.loads((folder / "agent.json").read_bytes())["accessibility"] == details
        server = create_server(
            project=tmp_path, local_only=True, measurement=f"ui:{folder.name}:{sha}"
        )
        _, handoff = asyncio.run(server.call_tool("get_ui_map", {}))
        assert (
            handoff == summary and "PRIVATE" not in str(handoff) and "127.0.0.1" not in str(handoff)
        )
        body = '<label for="PRIVATE">Field</label>' + body.replace("<button>", "<button>Save")
        replay = [*args, "--replay", str(folder), "--replay-sha", sha]
        fixed = cli.invoke(app, replay)
        assert fixed.exit_code == 0 and "NOT_REPRODUCED_IN_SCOPE" in fixed.output, fixed.output
        monkeypatch.setenv("TESTOS_AXE_PATH", str(tmp_path / "missing.js"))
        missing = cli.invoke(app, replay)
        assert missing.exit_code == 2 and "NOT_COMPARABLE" in missing.output, missing.output
        assert "axe_unavailable" in missing.output
        assert hits == ["/"] * 3
    finally:
        site.shutdown()
        thread.join()
        site.server_close()


def test_operator_effect_is_a_new_unapproved_plan():
    from testos_cli.ui_map import command_draft

    action = dict(
        test_id="select-4",
        ordinal=4,
        path="/panel",
        kind="select",
        digest="a" * 64,
        expect="restore",
    )
    base = Tour.model_validate(
        dict(
            origin="http://127.0.0.1",
            pages=["/panel"],
            data_revision="v1",
            explore="state-v1",
            discover=True,
            toggles=[action],
        )
    )
    check = dict(
        id=0,
        ordinal=4,
        kind="select",
        executed=True,
        result="FAIL",
        actual=dict(changed=False, restored=True),
        expected=dict(state="restore"),
        control_delta=2,
    )
    state = dict(fresh_state=True, checks=[check])
    data = dict(
        run_id="original",
        plan_hash=signature(base, False),
        gaps=[],
        runs=[dict(nodes=[dict(page=0, state=state)])],
    )
    request = dict(
        path="/panel",
        test_id="select-4",
        effect=dict(source="rule_v1", target="size", option="resize", kind="number"),
    )
    draft, meta = command_draft(base, data, request)
    assert meta["execution"] == "NOT_RUN" and meta["source_run"] == "original"
    assert signature(draft, False) != data["plan_hash"] == signature(base, False)
    assert draft.model_dump()["toggles"][0]["effect"] == request["effect"]
    for other in (
        dict(request, path="/unseen"),
        dict(request, test_id="select-5"),
        dict(request, approved=True),
        dict(request, effect={}),
    ):
        with pytest.raises(ValueError):
            command_draft(base, data, other)
    check["control_delta"] = 0
    with pytest.raises(ValueError):
        command_draft(base, data, request)
