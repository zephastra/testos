"""Scope-preserving follow-up drafts for applications with partial resource loads."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli.main import app
from testos_cli.ui_map import inventory, load_map, propose
from testos_cli.ui_tour import execute, pin_map, signature
from testos_gui.tour import Probe, Tour
from typer.testing import CliRunner


def discovery(**kw):
    return Tour(
        origin="http://127.0.0.1:8123", pages=["/"], discover=True, explore="state-v1", **kw
    )


def test_static_suggestions_are_bounded_by_real_requests():
    plan = discovery(assets=[f"/s{i}.css" for i in range(79)])
    probe = Probe(plan, "/", None, None)
    for name, kind in [
        ("/a.js", "script"),
        ("/b.css", "stylesheet"),
        ("/c.png", "fetch"),
        ("/d.js", "xhr"),
        ("/home", "script"),
        ("/e.js?x=1", "script"),
        ("/../a.js", "script"),
        ("/f.css", "image"),
        ("/g.png", "image"),
    ]:
        assert not probe.allowed(plan.origin + name, False, kind)
    assert not probe.allowed(plan.origin + "4/file.js", False, "script")
    assert probe.static == {"/a.js": "script", "/b.css": "stylesheet", "/g.png": "image"}
    node = dict(
        key="x",
        state=dict(static_candidates=probe.static, suggested_assets=sorted(probe.resources)),
        navigation="loaded",
        gaps=["blocked_path"],
        blocked_resources={"blocked_path": {"script": 1, "stylesheet": 1}},
    )
    doc = dict(runs=[dict(nodes=[node])], gaps=[dict(reason="blocked_path")], findings=[])
    draft, note = propose(plan, doc, "assets")
    assert draft.assets == plan.assets + ["/a.js"] and note["omitted_by_budget"] == 1
    assert not draft.toggles and note["execution"] == "NOT_RUN"
    with pytest.raises(ValueError):
        propose(draft, doc, "assets")
    doc["gaps"].append(dict(reason="blocked_method"))
    with pytest.raises(ValueError):
        propose(plan, doc, "assets")
    assert "forms" not in inventory(doc)
    node["state"] = {"static_candidates": []}
    with pytest.raises(ValueError):
        inventory(doc)


def test_page_filter_precedes_budget_and_never_seeds_missing_links():
    plan = discovery(max_pages=2)
    node = dict(depth=0, state=dict(suggested_pages=["/logo.PNG", "/other", "/match"]))
    doc = dict(runs=[dict(nodes=[node])], gaps=[], status="OBSERVED")
    draft, note = propose(plan, doc, "pages", include_pages=["/absent", "/match"])
    assert draft.pages == ["/", "/match"] and note["filtered"] == 2
    assert propose(plan, doc, "pages")[0].pages == ["/", "/other"]
    for paths in ([], ["/absent"], ["/match?x=1"], ["https://example.invalid/"]):
        with pytest.raises(ValueError):
            propose(plan, doc, "pages", include_pages=paths)


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium")
def test_review_assets_before_expansion(tmp_path):
    hits = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            css = self.path == "/main.css"
            self.send_response(200)
            self.send_header("Content-Type", "text/css" if css else "text/html")
            self.end_headers()
            self.wfile.write(
                b"body{color:black}"
                if css
                else (
                    b'<link href="/main.css" rel="stylesheet"><form><button>Go</button></form>'
                    b'<canvas></canvas><a href="/unrelated">A</a><a href="/more">B</a>'
                )
            )

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        plan, _ = pin_map(
            Tour(
                origin=f"http://127.0.0.1:{server.server_port}",
                pages=["/"],
                discover=True,
                explore="state-v1",
            )
        )
        folder, _, sha = execute(plan, tmp_path, "")
        _, data = load_map(folder, sha)
        assert hits == ["/"] and data["status"] == "INCOMPLETE"
        with pytest.raises(ValueError):
            propose(plan, data, "checks")
        file = tmp_path / "review.json"
        cli = CliRunner()
        args = ["ui-map", str(folder), "--mode", "assets", "--draft", str(file), "--sha"]
        assert cli.invoke(app, args + ["0" * 64]).exit_code == 2
        output = cli.invoke(app, args + [sha])
        assert output.exit_code == 0, output.output
        review = json.loads(output.output)
        assert review["draft"]["execution"] == "NOT_RUN"
        info = review["inventory"]
        assert info["loaded_without_gaps"] == 0 and info["suggested_static_files"] == 1
        assert [info[k] for k in ("buttons", "forms", "canvases")] == [1, 1, 1]
        draft = Tour.model_validate_json(file.read_bytes())
        assert hits == ["/"] and draft.assets == ["/main.css"] and not draft.toggles
        assert signature(plan, False) != signature(draft, False)
        folder, _, sha = execute(draft, tmp_path, "")
        target = tmp_path / "links.json"
        output = cli.invoke(
            app,
            [
                "ui-map",
                str(folder),
                "--sha",
                sha,
                "--draft",
                str(target),
                "--mode",
                "pages",
                "--include-page",
                "/more",
                "--include-page",
                "/missing",
            ],
        )
        assert output.exit_code == 0, output.output
        assert Tour.model_validate_json(target.read_bytes()).pages == ["/", "/more"]
        assert hits == ["/", "/", "/main.css"]
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
