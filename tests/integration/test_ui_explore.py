"""Isolated anonymous interaction tests. No paid provider is called."""

import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from testos_cli import explorer_choice
from testos_cli.main import app
from testos_cli.ui_explore import explore_map, preview, verify_report
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Chromium")


@pytest.fixture
def site():
    hits = []
    pages = {"/": b"<input>"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            hits.append(self.path)
            if self.path not in pages:
                return self.send_error(404)
            self.send_response(200)
            media = "text/javascript" if self.path == "/script/" else "text/html"
            self.send_header("Content-Type", media)
            self.end_headers()
            self.wfile.write(pages[self.path])

        def do_POST(self):
            hits.append("POST")
            self.send_error(403)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        Thread(target=http.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{http.server_port}", pages, hits
        finally:
            http.shutdown()


def discover(origin, root, **options):
    plan, _ = pin_map(
        Tour(origin=origin, pages=["/"], explore="state-v1", discover=True, **options)
    )
    folder, _, sha = execute(plan, root, "")
    return folder, sha


def test_cli_single_use_scope_and_exclusions(tmp_path, site, monkeypatch):
    origin, pages, hits = site
    pages["/"] = b"""<div style='height:0;overflow:hidden'><textarea></textarea></div>
      <input type=password><input type=file multiple><button onclick="fetch('/blocked')">x</button>
      <input type=file accept='image/*'><input disabled><input type=file accept='.txt'>
      <form><input required><input type=checkbox></form>"""
    folder, sha = discover(origin, tmp_path)
    cli = CliRunner()
    args = ["ui-explore", str(folder), "--sha", sha, "--limit", "1"]
    before = list(hits)
    draft = json.loads(cli.invoke(app, args).stdout)
    assert hits == before
    assert [a["kind"] for a in draft["actions"]] == ["text", "checkbox"]
    assert draft["pages"][0]["groups"][0]["required"] == [7]
    token = draft["approval"]
    for change in [["--goal", "attachments"], ["--limit", "2"]]:
        assert cli.invoke(app, [*args, *change, "--approve", token]).exit_code == 2
    assert hits == before
    result = cli.invoke(app, [*args, "--approve", token])
    assert result.exit_code == 1
    report = json.loads(result.stdout)
    assert report["reason"] == "budget" and report["verified"] == 1
    assert report["history"][0]["recovered"] and report["unverified"] == 8
    root = folder.parent / report["id"]
    verify = [*args, "--verify", report["id"], "--report-sha", report["report_sha"]]
    before = list(hits)
    assert cli.invoke(app, verify).exit_code == 0
    assert hits == before
    with monkeypatch.context() as patch:
        patch.chdir(folder.parent)
        assert cli.invoke(app, [verify[0], folder.name, *verify[2:]]).exit_code == 0
    audit = next((root / "agent-audit").glob("*/*.json"))
    raw = audit.read_bytes()
    altered = json.loads(raw)
    altered["record"]["result_digest"] = "a" * 64
    audit.write_text(json.dumps(altered))
    assert cli.invoke(app, verify).exit_code == 2
    audit.write_bytes(raw)
    choice = root / "001-choice.json"
    choice.write_text("{}")
    assert cli.invoke(app, verify).exit_code == 2
    assert hits == before
    assert len(list((root / "agent-audit").glob("*/*.json"))) == 1
    before = list(hits)
    assert cli.invoke(app, [*args, "--approve", token]).exit_code == 2
    assert hits == before and set(hits) == {"/"}
    draft = preview(folder, sha, 1, "attachments", None)
    assert [a["kind"] for a in draft["actions"]] == ["upload"]
    report = explore_map(folder, sha, 1, "attachments", None, draft["approval"])
    assert report["reason"] == "exhausted" and report["verified"] == 1
    assert set(hits) == {"/"}


@pytest.mark.parametrize("change", ["script", "control", "interaction"])
def test_drift_and_blocked_requests_stop_the_loop(tmp_path, site, change):
    origin, pages, hits = site
    pages["/"] = b"""<script src='/script/'></script><input><input type=checkbox>"""
    if change == "interaction":
        pages["/"] = b"""<input oninput="fetch('/blocked',{method:'POST'})"><input type=checkbox>"""
    pages["/script/"] = b"void 0"
    pin = dict(path="/script/", kind="script", sha256=hashlib.sha256(pages["/script/"]).hexdigest())
    folder, sha = discover(origin, tmp_path, resource_pins=[pin])
    draft = preview(folder, sha, 2, "mixed", None)
    if change == "script":
        pages["/script/"] = b"fetch('/blocked')"
    elif change == "control":
        pages["/"] += b"<button>added</button>"
    report = explore_map(folder, sha, 2, "mixed", None, draft["approval"])
    assert report["reason"] == "incomplete" and report["verified"] == 0
    assert len(report["history"]) == 1
    if change != "interaction":
        assert not report["operated"]
    if change == "script":
        assert "blocked_resource_changed" in report["history"][0]["gaps"]
    assert set(hits) <= {"/", "/script/"}


def test_driver_reobserves_and_untrusted_decisions_stop(tmp_path, site, monkeypatch):
    origin, pages, hits = site
    pages["/"] = b"""<button type=button aria-describedby=tip onmouseenter="tip.hidden=false"
      onmouseleave="tip.hidden=true">Private</button><span hidden id=tip role=tooltip>Info</span>
      <textarea rows=2>1\n2\n3\n4\n5\n6\n7\n8\n9\n10</textarea>"""
    folder, sha = discover(origin, tmp_path)
    model = dict(url="https://invalid.example", model="fake", secret="")
    draft = preview(folder, sha, 2, "navigation", model)
    sent = []

    def decide(base, config, body, headers):
        sent.append(body["messages"][1]["content"])
        return '{"action":"c2"}'

    monkeypatch.setattr(explorer_choice, "_request", decide)
    report = explore_map(folder, sha, 2, "navigation", model, draft["approval"])
    assert len(sent) == 2 and "Private" not in str(sent) and origin not in str(sent)
    assert "restored" in sent[1] and report["reason"] == "invalid_or_unavailable_decision"
    assert report["verified"] == 1 and report["history"][0]["kind"] == "scroll"
    assert "c2" not in json.dumps(json.loads(sent[1])["available"])
    draft = preview(folder, sha, 2, "navigation", None)
    report = explore_map(folder, sha, 2, "navigation", None, draft["approval"])
    assert report["verified"] == 2 and report["failed"] == 0
    assert set(hits) == {"/"}


def test_public_components_and_form_roundtrip(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<body data-step="begin">
    <button type=button aria-controls=drawer aria-expanded=false
      onclick="drawer.hidden=!drawer.hidden;this.setAttribute('aria-expanded',!drawer.hidden)">
      open</button><section hidden id=drawer><button>action</button></section>
    <button type=button aria-controls=modal onclick="modal.showModal()">open</button>
    <dialog id=modal>dialog</dialog>
    <details><summary>Menu</summary>more</details>
    <button type=button aria-pressed=false onclick="this.setAttribute('aria-pressed',
      this.getAttribute('aria-pressed')==='false')">toggle</button>
    <button type=button popovertarget=box>open</button><div id=box popover>menu</div>
    <select multiple><option selected>a</option><option>b</option></select>
    <button type=button onclick="document.body.dataset.step=
       document.body.dataset.step==='begin'?'end':'begin'">cycle</button>
    <form><button>Submit</button></form>
    <button type=button onclick="fetch('/unexpected')">unknown</button>
    <input type=password><button disabled>off</button>
    <a href="/unknown">Outside</a><a href="/?q=1">query</a>
    <a href="/" download>download</a><a href="https://invalid.example/">outside</a>
    """
    folder, sha = discover(
        origin,
        tmp_path,
        cycles=[
            dict(
                path="/", ordinal=7, element="body", attribute="data-step", values=["begin", "end"]
            )
        ],
    )
    draft = preview(folder, sha, 10, "mixed", None)
    assert [a["kind"] for a in draft["actions"]] == [
        "panel",
        "dialog_open",
        "panel",
        "pressed",
        "panel",
        "multi",
        "cycle",
    ]
    assert {g["reason"] for g in draft["excluded"]} == {
        "hidden",
        "form_action",
        "button_unreviewed",
        "disabled",
        "private",
        "outside_pages",
        "query",
        "link_effect",
        "external",
    }
    report = explore_map(folder, sha, 10, "mixed", None, draft["approval"])
    assert report["reason"] == "exhausted" and report["verified"] == 7, report
    assert report["unverified"] == 9 and set(hits) == {"/"}
    ref = report["id"] + ":" + report["report_sha"]
    args = ["ui-explore", str(folder), "--sha", sha, "--coverage", ref]
    before = list(hits)
    combined = CliRunner().invoke(app, args)
    assert combined.exit_code == 0
    summary = json.loads(combined.stdout)
    assert summary["verified"] == 7 and sum(x["count"] for x in summary["unresolved"]) == 9
    assert CliRunner().invoke(app, [*args, "--coverage", ref]).exit_code == 2
    assert CliRunner().invoke(app, [*args, "--approve", draft["approval"]]).exit_code == 2
    assert CliRunner().invoke(app, [*args[:-1], ref + "0"]).exit_code == 2
    assert hits == before
    assert all(x["recovered"] for x in report["history"])
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report


@pytest.mark.parametrize(
    "mode", ["ok", "different", "cancel", "other", "drift", "wrong_destination", "popup"]
)
def test_click_requires_exact_registered_landing(site, tmp_path, mode, monkeypatch):
    origin, pages, hits = site
    pages["/"] = b'<a href="/ok">open</a>'
    pages["/ok"] = b"<input><p>target</p>"
    if mode in ("cancel", "other", "popup"):
        extra = {"other": "location.href='/unapproved'", "popup": "window.open('/ok')"}.get(
            mode, ""
        )
        pages["/"] += (
            "<script>document.addEventListener('click', e=>{"
            "e.preventDefault();" + extra + "})</script>"
        ).encode()
    plan, _ = pin_map(Tour(origin=origin, pages=["/", "/ok"], explore="state-v1", discover=True))
    folder, _, sha = execute(plan, tmp_path, "")
    draft = preview(folder, sha, 1, "navigation", None)
    assert draft["actions"][0]["landing"]["path"] == "/ok"
    hits.clear()
    if mode == "different":
        pages["/ok"] = b"<button>unrelated</button>"
    if mode == "drift":
        pages["/"] = b'<a href="/unapproved">open</a>'
    if mode == "wrong_destination":
        pages["/ok"] = b"<script>location.replace('/unapproved')</script>"
    report = explore_map(folder, sha, 1, "navigation", None, draft["approval"])
    assert set(hits) <= {"/", "/ok"}
    assert hits.count("/ok") == int(mode in ("ok", "different", "wrong_destination"))
    if mode == "ok":
        assert report["reason"] == "exhausted" and report["verified"] == 1
        assert report["history"][0]["recovered"]
        from testos_cli import ui_map

        item = report["history"][0]
        child = folder.parent / report["id"] / item["run"]
        _, data = ui_map.load_map(child, item["sha"])
        del data["runs"][0]["nodes"][0]["state"]["checks"][0]["landed_state"]
        with monkeypatch.context() as patch:
            patch.setattr(ui_map, "validate_replay", lambda *args: data)
            with pytest.raises(ValueError, match="Incomplete gesture evidence"):
                ui_map.load_map(child, item["sha"])
    elif mode == "different":
        assert report["reason"] == "failed" and report["failed"] == 1
    else:
        assert report["reason"] == "incomplete" and report["verified"] == 0, report
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report


def test_bad_menu_does_not_pass_on_flag_alone(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<button type=button aria-controls=p aria-expanded=false
    onclick="this.setAttribute('aria-expanded',true)">open</button>
    <div id=p hidden>menu</div>"""
    folder, sha = discover(origin, tmp_path)
    draft = preview(folder, sha, 1, "navigation", None)
    r = explore_map(folder, sha, 1, "navigation", None, draft["approval"])
    assert r["reason"] == "failed" and r["failed"] == 1


def next_ref(report):
    return report["id"] + ":" + report["report_sha"]


def path_run(folder, sha, parent=None, limit=4):
    follow = next_ref(parent) if parent else ""
    draft = preview(folder, sha, limit, "paths", None, follow)
    assert draft["approval"], draft
    report = explore_map(folder, sha, limit, "paths", None, draft["approval"], follow)
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report
    return report


@pytest.mark.parametrize("explicit", [True, False])
def test_navigation_pair_round_trip_and_replay(site, tmp_path, explicit):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    ref = b'type="button" aria-controls="side"' if explicit else b'id="open-side"'
    pages["/"] = (
        b"<button aria-label='a' "
        + ref
        + b"""></button>
    <nav id=side aria-expanded=true><a href="/">x</a></nav>
    <script>
    document.querySelector('button').addEventListener('click',()=>{
      const n=document.querySelector('nav');
      n.hidden=!n.hidden;n.setAttribute('aria-expanded',String(!n.hidden));
    });
    </script>"""
    )
    folder, sha = discover(origin, tmp_path, navigation_pairs=True)
    assert all(a["kind"] != "nav_toggle" for a in preview(folder, sha, 2, "mixed", None)["actions"])
    result = path_run(folder, sha)
    assert result["verified"] == 1 and result["failed"] == 0, result
    item = result["history"][0]
    assert item["kind"] == "nav_toggle" and item["recovered"]
    assert item["trail"][0]["actual"]["visible_again"]
    assert coverage_report(folder, sha, [next_ref(result)])["by_kind"] == {"nav_toggle": 1}
    assert set(hits) == {"/"}


def test_navigation_pairs_require_clear_relationship_and_visible_effect(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<button id=flip-menu aria-label=x></button>
    <nav id=menu aria-expanded=true><a href="/">x</a></nav>
    <form><button id=view-main aria-label=x></button>
    <nav id=main aria-expanded=true><a href="/">x</a></nav></form>
    <button id=other aria-label=x></button><nav id=end aria-expanded=true><a href="/">x</a></nav>
    <script>document.querySelector('button').addEventListener('click',()=>{
       const n=document.querySelector('nav');n.setAttribute('aria-expanded','false');
       n.setAttribute('aria-hidden','true');
    });</script>"""
    folder, sha = discover(origin, tmp_path)
    assert not preview(folder, sha, 2, "paths", None)["approval"]
    folder, sha = discover(origin, tmp_path, navigation_pairs=True)
    assert len(preview(folder, sha, 2, "paths", None)["actions"]) == 1
    check = path_run(folder, sha)
    assert check["history"][0]["result"] != "PASS"
    assert set(hits) == {"/"}


MENU_FIXTURE = b"""<table><tr><th>NeverShare
 <svg width="30" height="30" style="cursor:pointer"><rect width="30" height="30"/></svg>
 </th></tr></table><div id="links" style="display:none">
 <a href="/blocked">SecretName</a><a href="/other">two</a></div><script>
 const menu=document.getElementById('links');
 document.querySelector('svg').addEventListener('click',e=>{
 e.stopPropagation();menu.style.display='block'});
 document.body.addEventListener('click',()=>menu.style.display='none');</script>"""


VIEW_MENU = MENU_FIXTURE.replace(b"<table>", b"<table><thead>").replace(
    b"</table>", b"</thead><tbody><tr><td>SecretCell</td></tr></tbody></table>"
)
VIEW_OPTIONS = dict(control_context=True, view_context=True, data_revision="v1")


def test_view_query_read_only_and_offline(site, tmp_path, monkeypatch):
    from testos_cli import ui_agent

    origin, pages, hits = site
    query = "mode=compact"
    pages["/?" + query] = VIEW_MENU
    monkeypatch.setenv("TESTOS_PUBLIC_VIEW_QUERY", query)
    folder, sha = discover(
        origin,
        tmp_path,
        **VIEW_OPTIONS,
        icon_menus=True,
        view_query_sha256=hashlib.sha256(query.encode()).hexdigest(),
    )
    with pytest.raises(ValueError):
        preview(folder, sha, 1, "mixed", None)
    session, offer = path_session(folder, sha)
    (card,) = offer["available"]
    assert card["context_counts"] == dict(columns=1, cells=1, blank=0)
    result = session.call(dict(turn=offer["turn"], action=card["id"]))
    assert result["supplemental_verified"] == 1 and result["verified"] == 0
    assert result["excluded_effects"] == {"link_effect": 2}
    assert set(hits) == {"/?" + query}
    before = hits.copy()
    monkeypatch.delenv("TESTOS_PUBLIC_VIEW_QUERY")
    receipt = ui_agent.result_summary(folder, sha, result["run"], result["report_sha"])
    assert receipt["checks"][0]["context_counts"] == card["context_counts"]
    assert hits == before
    for private in (query, "NeverShare", "SecretCell", "SecretName", origin):
        assert private not in json.dumps([offer, result, receipt])
    assert all(query not in file.read_text(encoding="utf-8") for file in tmp_path.rglob("*.json"))


def test_view_context_list_counts_and_restoration(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<form>
    <select multiple
      onchange="document.getElementById('cmd').disabled=!this.selectedOptions.length">
      <option>PrivateExample</option></select>
    <select multiple></select><button disabled id="cmd">Save</button></form>"""
    folder, sha = discover(origin, tmp_path, **VIEW_OPTIONS)
    session, offer = path_session(folder, sha)
    (card,) = offer["available"]
    assert card["context_counts"] == dict(options=1, selected=0, empty_peers=1)
    result = session.call(dict(turn=offer["turn"], action=card["id"]))
    assert result["verified"] == 1 and result["checked"][0]["recovered"]
    assert result["excluded_effects"] == {"form_action": 1}
    assert "PrivateExample" not in json.dumps([offer, result])
    assert set(hits) == {"/"}


def test_view_drift_blocks_before_action(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = VIEW_MENU
    folder, sha = discover(origin, tmp_path, **VIEW_OPTIONS, icon_menus=True)
    pages["/"] = VIEW_MENU.replace(b"SecretCell", b" ")
    report = path_run(folder, sha)
    (item,) = report["history"]
    assert item["result"] == "UNTESTED" and not item["operated"]
    assert "view_changed" in item["gaps"]
    assert report["supplemental_verified"] == report["verified"] == 0
    assert not report["observed_only"] and set(hits) == {"/"}


def test_view_context_requires_restored_counts(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = VIEW_MENU.replace(
        b"e.stopPropagation();", b"e.stopPropagation();document.querySelector('td').innerText='';"
    )
    folder, sha = discover(origin, tmp_path, **VIEW_OPTIONS, icon_menus=True)
    report = path_run(folder, sha)
    (item,) = report["history"]
    assert item["result"] == "UNTESTED" and "view_not_restored" in item["gaps"]
    assert report["supplemental_verified"] == report["verified"] == 0
    assert not report["observed_only"] and set(hits) == {"/"}


def test_view_context_omits_private_cells(site, tmp_path):
    from testos_cli.ui_map import load_map

    origin, pages, hits = site
    pages["/"] = VIEW_MENU.replace(b"<td>", b"<td data-private>")
    folder, sha = discover(origin, tmp_path, **VIEW_OPTIONS, icon_menus=True)
    _, data = load_map(folder, sha)
    state = data["runs"][0]["nodes"][0]["state"]
    assert state["menu_icons"] and not state["view_context"]["columns"]
    assert not preview(folder, sha, 1, "paths", None)["approval"]
    assert set(hits) == {"/"}


def test_icon_menu_offline_replay(site, tmp_path):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = MENU_FIXTURE
    folder, sha = discover(origin, tmp_path, control_context=True, icon_menus=True)
    report = path_run(folder, sha)
    assert report["supplemental_verified"] == 1, report["history"]
    assert report["verified"] == report["dynamic_verified"] == 0
    assert not report["dependencies"] and len(report["observed_only"]) == 2
    assert not preview(folder, sha, 1, "paths", None, next_ref(report))["approval"]
    summary = coverage_report(folder, sha, [next_ref(report)], review_gaps=True)
    assert summary["unverified"] == summary["discovered"] == 2
    assert all(r["next_review"] == "review_excluded_effect" for r in summary["gap_review"])
    assert set(hits) == {"/"}


def test_compare_prerequisites_offline_with_an_unseen_effect(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = MENU_FIXTURE
    first, sha = discover(origin, tmp_path, control_context=True, icon_menus=True)
    prior = path_run(first, sha)
    # Same inventory and trigger. Now one link stays hidden in the expanded menu.
    pages["/"] = MENU_FIXTURE.replace(
        b"e.stopPropagation();", b"e.stopPropagation();menu.lastElementChild.hidden=true;"
    )
    second, digest = discover(origin, tmp_path, control_context=True, icon_menus=True)
    after = path_run(second, digest)
    before = hits.copy()
    args = [
        "ui-explore",
        str(second),
        "--sha",
        digest,
        "--review-gaps",
        "--coverage",
        next_ref(after),
        "--previous",
        str(first),
        "--previous-sha",
        sha,
        "--previous-coverage",
    ]
    cli = CliRunner()
    result = cli.invoke(app, [*args, next_ref(prior)])
    assert result.exit_code == 0, result.output
    summary = json.loads(result.stdout)
    assert summary["verified"] == 0 and summary["unverified"] == 2
    review = summary["prerequisites"]
    assert review["execution"] == "NOT_RUN" and review["review_required"] == 1
    (row,) = review["triggers"]
    assert row["status"] == "effects_changed" and row["source"] == "icon"
    assert len(row["prior"]) == 2 and len(row["current"]) == 1
    assert "SecretName" not in result.stdout
    assert cli.invoke(app, [*args, next_ref(after)]).exit_code == 2
    assert cli.invoke(app, [*args, next_ref(prior), "--approve", "x"]).exit_code == 2
    assert cli.invoke(app, args[:-1]).exit_code == 2
    assert (
        cli.invoke(
            app,
            [
                *args[:7],
                "--previous",
                str(second),
                "--previous-sha",
                digest,
                "--previous-coverage",
                next_ref(after),
            ],
        ).exit_code
        == 2
    )
    assert before == hits and set(hits) == {"/"}


def test_icon_menu_scoped_agent_and_evidence(site, tmp_path):
    from testos_cli import ui_agent
    from testos_cli.ui_map import load_map
    from testos_gui.dependencies import verify_path

    origin, pages, hits = site
    pages["/"] = MENU_FIXTURE
    folder, sha = discover(origin, tmp_path, control_context=True)
    old, _ = load_map(folder, sha)
    assert "icon_menus" not in old.model_dump()
    assert not preview(folder, sha, 1, "paths", None)["approval"]
    with pytest.raises(ValueError):
        Tour(origin=origin, pages=["/"], discover=True, explore="state-v1", icon_menus=True)
    folder, sha = discover(origin, tmp_path, control_context=True, icon_menus=True)
    assert not preview(folder, sha, 1, "mixed", None)["approval"]
    session, offer = path_session(folder, sha)
    (card,) = offer["available"]
    assert card["supplemental"] and not card["dynamic"] and card["possible_links"] == 2
    result = session.call(dict(turn=offer["turn"], action=card["id"]))
    assert result["status"] == "FINISHED" and result["supplemental_verified"] == 1
    assert result["excluded_effects"] == {"link_effect": 2}
    assert not result["review_required"] and not result["available"]
    before = hits.copy()
    receipt = ui_agent.result_summary(folder, sha, result["run"], result["report_sha"])
    assert receipt["checks"] == result["evidence"]
    assert receipt["checks"][0]["observations"] == dict(
        changed=True, visible_links=2, dismissed=True, restored=True
    )
    for private in ("NeverShare", "SecretName", "/blocked", origin):
        assert private not in json.dumps([offer, result, receipt])
    report = verify_report(folder, sha, result["run"], result["report_sha"])
    (step,) = report["history"]
    plan, evidence = load_map(folder.parent / result["run"] / step["run"], step["sha"])
    page = evidence["state_map"]["profiles"][0]["pages"][0]
    assert page["verified"] == 0 and page["unverified"] == 2 and page["supplemental_verified"] == 1
    check = evidence["runs"][0]["nodes"][0]["state"]["checks"][0]
    verify_path(plan.toggles[0], [], check)
    check["trail"][0]["held"].pop()
    with pytest.raises(ValueError):
        verify_path(plan.toggles[0], [], check)
    assert before == hits and set(hits) == {"/"}


@pytest.mark.parametrize("fault", ["no_open", "no_close", "replace", "request", "drift", "mutate"])
def test_icon_menu_requires_same_links_and_recovery(site, tmp_path, fault):
    origin, pages, hits = site
    change = {
        "no_open": b"",
        "no_close": b"",
        "replace": b"menu.innerHTML=menu.innerHTML;",
        "request": b"fetch('/blocked',{method:'POST'});",
        "drift": b"",
        "mutate": b"document.querySelector('input').checked=true;",
    }[fault]
    pages["/"] = MENU_FIXTURE.replace(b"e.stopPropagation();", b"e.stopPropagation();" + change)
    if fault == "no_open":
        pages["/"] = pages["/"].replace(b"display='block'", b"display='none'")
    if fault == "no_close":
        pages["/"] = pages["/"].replace(b"display='none'", b"display='block'")
    if fault == "mutate":
        pages["/"] += b"<input type=checkbox disabled>"
    folder, sha = discover(origin, tmp_path, control_context=True, icon_menus=True)
    if fault == "drift":
        pages["/"] = MENU_FIXTURE.replace(b'width="30"', b'width="36"')
    report = path_run(folder, sha)
    assert report["verified"] == report["supplemental_verified"] == 0
    assert report["history"][0]["result"] == "UNTESTED", report
    assert not report["dependencies"] and not report["observed_only"]
    assert set(hits) == {"/"}


@pytest.mark.parametrize("unsafe", ["private", "ambiguous", "passive"])
def test_icon_menu_ignores_unqualified_candidates(site, tmp_path, unsafe):
    origin, pages, _ = site
    pages["/"] = {
        "private": MENU_FIXTURE.replace(b"<th>", b"<th data-private>"),
        "ambiguous": MENU_FIXTURE + b'<div hidden><a href="/">X</a><a href="/">Y</a></div>',
        "passive": MENU_FIXTURE.replace(b"cursor:pointer", b"cursor:default"),
    }[unsafe]
    folder, sha = discover(origin, tmp_path, control_context=True, icon_menus=True)
    assert not preview(folder, sha, 1, "paths", None)["approval"]


def test_declared_control_context_is_a_hint_not_an_approval(site, tmp_path):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<button type=button aria-controls=screen onclick="screenBox.showModal()">
      NeverShare</button><dialog id=screen><input type=checkbox><input type=password>
      <input data-private><form><button>submit</button></form></dialog>
      <form><select multiple></select><button disabled>blocked</button></form>
      <div style="display:none"><input><textarea></textarea></div>
      <script>const screenBox=document.getElementById("screen")</script>"""
    folder, sha = discover(origin, tmp_path, control_context=True)
    session, offer = path_session(folder, sha)
    (card,) = offer["available"]
    assert card["declared_unverified"] == {"hidden": 2}
    assert offer["verified"] == 0 and "NeverShare" not in json.dumps(offer)
    result = session.call(dict(turn=offer["turn"], action=card["id"]))
    assert result["verified"] == 1 and not result["available"] and result["review_required"]
    before = hits.copy()
    report = coverage_report(
        folder, sha, [result["run"] + ":" + result["report_sha"]], review_gaps=True
    )
    rows = {row["ordinal"]: row for row in report["gap_review"]}
    assert rows[1]["context"]["controllers"] == [0]
    assert rows[1]["next_review"] == "preview_observed_path"
    assert rows[4]["next_review"] == rows[6]["next_review"] == "require_write_scope_and_oracle"
    assert rows[6]["context"]["empty_lists"] == 1
    assert rows[7]["context"]["group"] == rows[8]["context"]["group"]
    assert rows[7]["context"]["group"] != rows[1]["context"]["group"]
    assert rows[7]["next_review"] == "review_blocking_container"
    assert all("context" not in rows.get(i, {}) for i in (2, 3))
    assert hits == before and set(hits) == {"/"} and report["verified"] == 1


def test_ambiguous_declarations_are_not_controllers(site, tmp_path):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<input type=checkbox aria-controls=duplicate>
        <section id=duplicate hidden><input></section><section id=duplicate></section>
        <button data-private aria-controls=other>private</button>
        <section id=other hidden><input></section>"""
    folder, sha = discover(origin, tmp_path, control_context=True)
    first = path_run(folder, sha)
    report = coverage_report(folder, sha, [next_ref(first)], review_gaps=True)
    assert len(report["gap_review"]) == 2
    assert all("controllers" not in row["context"] for row in report["gap_review"])
    assert report["verified"] == 1 and set(hits) == {"/"}


def test_gap_review_links_state_changes_without_clicking(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""
     <input type=checkbox onchange="document.getElementById('x').disabled=!this.checked">
     <form><button disabled id=x>submit</button></form>
     <div style="height:0; overflow:hidden"><textarea></textarea></div>
     <span hidden><input></span><button onclick="fetch('/forbidden')">sensitive-label</button>
     <span style="display:none"><input></span><div inert><input></div>
     <fieldset disabled><input></fieldset><dialog><input></dialog>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    args = ["ui-explore", str(folder), "--sha", sha, "--review-gaps"]
    cli = CliRunner()
    before = hits.copy()
    assert cli.invoke(app, args).exit_code == 2
    result = cli.invoke(app, [*args, "--coverage", next_ref(first)])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["verified"] == 1 and report["unverified"] == 8
    rows = report["gap_review"]
    assert [row["barrier"] for row in rows] == [
        "native_disabled",
        "ancestor_clip",
        "parent_hidden",
        "missing_expected_state",
        "parent_display_none",
        "inert",
        "inherited_disabled",
        "closed_dialog",
    ]
    (event,) = rows[0]["observations"]
    assert (event["trigger"], event["change"], event["excluded"]) == (0, "enabled", "form_action")
    assert "sensitive-label" not in result.stdout
    assert hits == before and set(hits) == {"/"}


def test_obstructed_opener_keeps_anonymous_failure_category(site, tmp_path):
    from testos_cli.ui_map import load_map

    origin, pages, hits = site
    pages["/"] = b"""<button type=button aria-controls=w onclick="w.showModal()">
      PrivateExampleLabel</button><dialog id=w><input type=checkbox></dialog>
      <div style="position:fixed;inset:0;z-index:99"></div>"""
    folder, sha = discover(origin, tmp_path)
    report = path_run(folder, sha)
    (attempt,) = report["history"]
    assert not attempt["operated"] and attempt["result"] == "UNTESTED"
    assert "interaction_incomplete" in attempt["gaps"] and report["verified"] == 0
    _, data = load_map(folder.parent / report["id"] / attempt["run"], attempt["sha"])
    (check,) = data["runs"][0]["nodes"][0]["state"]["checks"]
    assert check["interruption"] == dict(category="timeout", phase="awaiting_gesture", depth=1)
    assert "PrivateExampleLabel" not in json.dumps(check) and set(hits) == {"/"}


def test_replay_nested_dialog_prerequisites(site, tmp_path):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<button type=button aria-controls=w onclick="w.showModal()">open</button>
    <dialog id=w><input id=c type=checkbox onchange="t.disabled=!this.checked">
    <input id=t required disabled minlength=3 maxlength=10>
    <input type=password><input type=file>
    <form><button>submit</button></form><button onclick="fetch('/unexpected')">other</button>
    </dialog>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert first["verified"] == 1 and first["failed"] == 0, first
    assert [(e["reason"], e["kind"], e["replayed"]) for e in first["dependencies"]] == [
        ("revealed", "checkbox", False)
    ]
    pending = coverage_report(folder, sha, [next_ref(first)], review_gaps=True)["gap_review"]
    checkbox = next(row for row in pending if row["ordinal"] == 1)
    assert checkbox["observations"][0]["change"] == "revealed"
    assert checkbox["observations"][0]["excluded"] is None
    before = list(hits)
    args = ["ui-explore", str(folder), "--sha", sha, "--goal", "paths", "--follow", next_ref(first)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0
    draft = json.loads(result.stdout)
    assert [a["kind"] for a in draft["actions"]] == ["checkbox"]
    assert draft["actions"][0]["ordinal"] == 1
    assert CliRunner().invoke(app, [*args, "--approve", first["approval"]]).exit_code == 2
    assert hits == before
    second = path_run(folder, sha, first)
    assert [(e["reason"], e["replayed"]) for e in second["dependencies"]] == [
        ("revealed", True),
        ("enabled", False),
    ], second
    third = path_run(folder, sha, second)
    assert third["verified"] == 1 and third["history"][0]["recovered"], third
    assert all(e["replayed"] for e in third["dependencies"])
    assert third["history"][0]["trail"][2]["actual"]["case_short"]
    assert set(hits) == {"/"}
    before = list(hits)
    total = coverage_report(folder, sha, list(map(next_ref, [first, second, third])))
    assert (total["verified"], total["discovered"]) == (3, 7)
    with pytest.raises(ValueError):
        preview(folder, sha, 4, "paths", None, next_ref(third))
    assert hits == before
    # The leaf report also depends on the original proof and cannot stand alone.
    archive = folder.parent / first["id"] / "001-check.json"
    archive.write_text("{}")
    with pytest.raises(ValueError):
        verify_report(folder, sha, third["id"], third["report_sha"])


def test_inserted_targets_never_take_an_existing_slot(site, tmp_path):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<div id=fields></div><input type=checkbox onchange="fields.replaceChildren(
    ...(this.checked?[document.createElement('input')]:[]))"><button>ignored</button>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert first["dependencies"][0]["reason"] == "inserted", first
    assert first["dependencies"][0]["original"] is None
    second = path_run(folder, sha, first)
    assert second["dynamic_verified"] == 1 and second["verified"] == 0, second
    total = coverage_report(folder, sha, [next_ref(first), next_ref(second)])
    assert (total["verified"], total["discovered"]) == (1, 2)
    assert set(hits) == {"/"}


@pytest.mark.parametrize("change", ["target", "network", "restore"])
def test_stop_when_revealed_target_changes(site, tmp_path, change):
    origin, pages, hits = site
    pages["/"] = b"""<input type=checkbox onchange="field.hidden=!this.checked">
     <input id=field hidden>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert first["verified"] == 1
    if change == "target":
        pages["/"] = pages["/"].replace(b"id=field", b"id=field name=changed")
    if change == "network":
        pages["/"] = pages["/"].replace(b"field.hidden=", b"fetch('/forbidden');field.hidden=")
    if change == "restore":
        pages["/"] = pages["/"].replace(b"field.hidden=!this.checked", b"field.hidden=false")
    result = path_run(folder, sha, first)
    assert result["verified"] == 0 and result["reason"] == "incomplete", result
    if change != "restore":
        assert len(result["history"][0]["trail"]) == 1
    assert set(hits) == {"/"}


def test_choice_can_enable_cascading_select(site, tmp_path):
    origin, pages, hits = site
    pages[
        "/"
    ] = b"""<select onchange="child.length=1;if(this.selectedIndex)child.add(new Option('B'))">
    <option>one</option><option>two</option></select>
    <select id=child><option>Choose</option></select>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert [e["reason"] for e in first["dependencies"]] == ["options"], first
    follow = next_ref(first)
    with pytest.raises(ValueError):
        preview(folder, sha, 61, "paths", None, follow)
    with pytest.raises(ValueError):
        preview(folder, sha, 4, "forms", None, follow)
    second = path_run(folder, sha, first)
    assert second["verified"] == 1 and second["dependencies"][0]["replayed"], second
    assert set(hits) == {"/"}


def test_compare_exposure_needs_matching_discoveries(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<style>@media(min-width:640px){input{display:none}}</style>
    <input><input type=password>"""
    old, sha1 = discover(origin, tmp_path)
    new, sha2 = discover(origin, tmp_path, views=["mobile"])
    different, sha3 = discover(origin, tmp_path, views=["mobile"], data_revision="other")
    before = list(hits)
    cli = CliRunner()

    def args(folder, sha):
        return [
            "ui-map",
            str(folder),
            "--sha",
            sha,
            "--mode",
            "viewport",
            "--previous",
            str(old),
            "--previous-sha",
            sha1,
        ]

    result = cli.invoke(app, args(new, sha2))
    assert result.exit_code == 0, result.output
    change = json.loads(result.stdout)["visibility"]
    assert change["changes"] == [dict(page=0, ordinal=0, tag="input", change="exposed")]
    assert cli.invoke(app, args(old, sha1)).exit_code == 2
    assert cli.invoke(app, args(different, sha3)).exit_code == 2
    assert cli.invoke(app, [*args(new, sha2), "--draft", str(tmp_path / "bad.json")]).exit_code == 2
    assert hits == before


def test_popup_only_observes_actions_requiring_separate_permission(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<details><summary>show</summary><form method="POST">
    <button type=submit>save</button><input type=password><input type=text></form></details>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert first["observed_only"] == [
        dict(
            page=0,
            path=first["history"][0]["id"],
            trigger=0,
            depth=1,
            ordinal=1,
            original=1,
            reason="revealed",
            excluded="form_action",
        )
    ]
    assert [a["kind"] for a in first["dependencies"]] == ["text"]
    assert not preview(folder, sha, 1, "forms", None)["actions"]
    second = path_run(folder, sha, first)
    assert second["verified"] == 1 and second["dependencies"][0]["replayed"]
    assert set(hits) == {"/"}


def test_tab_must_reopen_before_edit(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<div role=tablist>
    <button id=a role=tab aria-selected=true aria-controls=p>one</button>
    <button id=b role=tab aria-selected=false aria-controls=q>two</button></div>
    <section id=p>content</section><section id=q hidden><input></section>
    <script>for(const t of [a,b])t.onclick=()=>{
      a.setAttribute('aria-selected',t===a);b.setAttribute('aria-selected',t===b);
      p.hidden=t!==a;q.hidden=t!==b;}</script>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert first["dependencies"][0]["kind"] == "text"
    second = path_run(folder, sha, first)
    assert second["verified"] == 1 and second["dependencies"][0]["replayed"]
    assert set(hits) == {"/"}


def test_step_and_format_require_browser_validity_and_recovery(site, tmp_path):
    origin, pages, hits = site
    pages["/"] = b"""<form method=post>
    <input type=number min=-0.30 max=0.62 step=0.05 required>
    <input type=number min=0 max=1 step=0.2>
    <input pattern="[A-Z]{2}[0-9]{4}" required>
    <input pattern="[0-9]{8}" id=secret>
    <input pattern=".*[0-9]+">
    <input type=number step=any min=0 max=100>
    <button>save</button></form>"""
    folder, sha = discover(origin, tmp_path)
    draft = preview(folder, sha, 4, "forms", None)
    assert [a["kind"] for a in draft["actions"]] == ["stepped", "stepped", "pattern"]
    report = explore_map(folder, sha, 4, "forms", None, draft["approval"])
    assert report["verified"] == 3 and report["failed"] == 0, report
    assert set(hits) == {"/"}
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report
    checks = []
    for item in report["history"]:
        raw = (folder.parent / report["id"] / item["run"] / "tour.json").read_bytes()
        assert b"MM4444" not in raw and b"[A-Z]" not in raw
        check = json.loads(raw)["runs"][0]["nodes"][0]["state"]["checks"][0]
        assert check["actual"]["restored"]
        checks.append(check["actual"])
    assert any(row.get("case_off_grid_max") for row in checks)
    assert any(row.get("case_off_grid") for row in checks)
    assert any(row.get("case_group2") for row in checks)


def test_same_option_label_can_mask_a_changed_value(site, tmp_path):
    origin, pages, hits = site
    pages[
        "/"
    ] = b"""<select onchange="child.length=1;if(this.selectedIndex)child.add(new Option('B','v1'))">
    <option>one</option><option>two</option></select>
    <select id=child onchange="fetch('/blocked')"><option>Choose</option></select>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert first["dependencies"][0]["reason"] == "options"
    pages["/"] = pages["/"].replace(b"'v1'", b"'v2'")
    second = path_run(folder, sha, first)
    assert second["verified"] == 0 and second["reason"] == "incomplete"
    assert len(second["history"][0]["trail"]) == 1
    assert "prerequisite_changed" in second["history"][0]["gaps"]
    assert set(hits) == {"/"}


def test_child_step_requires_complete_intermediate_evidence(site, tmp_path):
    from testos_cli.ui_map import load_map
    from testos_gui.dependencies import verify_path

    origin, pages, _ = site
    pages["/"] = b"""<input type=checkbox onchange="code.hidden=!this.checked">
      <input id=code hidden pattern="[A-Z]{3}[0-9]{2}">"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    second = path_run(folder, sha, first)
    item = second["history"][0]
    authorized, archive = load_map(folder.parent / second["id"] / item["run"], item["sha"])
    check = archive["runs"][0]["nodes"][0]["state"]["checks"][0]
    assert check["result"] == "PASS" and check["trail"][1]["actual"]["case_group2"]
    del check["trail"][1]["actual"]["case_group2"]
    with pytest.raises(ValueError):
        verify_path(authorized.toggles[0], authorized.chain, check)


def test_field_hints_and_approval_are_separate(tmp_path, site, monkeypatch):
    from testos_cli import field_advice
    from testos_cli.project_scan import fingerprint

    origin, pages, hits = site
    pages["/"] = b"""<form><input type=password value="private">
      <label>HiddenWord<input name="InternalName" required maxlength="20"></label>
      <input type=number min=1 max=3>
      <input type=email autocomplete="email"><input data-private>
      <button type=submit>Submit</button></form>"""
    folder, sha = discover(origin, tmp_path)
    cli = CliRunner()
    args = ["ui-explore", str(folder), "--sha", sha, "--goal", "forms", "--limit", "3"]
    calls = []

    def request(_base, _cfg, body, _headers):
        calls.append(json.loads(body["messages"][1]["content"]))
        return '{"c1":"name","c2":"quantity","c3":"quantity"}'

    monkeypatch.setenv("TESTOS_VISION_URL", "https://provider.invalid")
    monkeypatch.setenv("TESTOS_VISION_MODEL", "mock")
    monkeypatch.setattr(field_advice, "_request", request)
    labels = tmp_path / "labels.json"
    aliases = {"c1": "Full name", "c2": "Item count", "c3": "Unit count"}
    suggest = [*args, "--fields", "--model", "--labels", str(labels)]
    labels.write_text(json.dumps(dict(source_sha="b" * 64, labels=aliases)))
    assert cli.invoke(app, suggest).exit_code == 2
    labels.write_text(json.dumps(dict(source_sha=sha, labels=aliases)))
    initial = list(hits)
    pre = json.loads(cli.invoke(app, suggest).stdout)
    assert len(pre["send"]) == 3 and not calls and hits == initial
    assert all(s not in str(pre) for s in [origin, "private", "HiddenWord", "InternalName"])
    assert pre["send"][1]["bounds"] == ["1", "3", "1"]
    token = pre["approval"]
    assert cli.invoke(app, [*args, "--approve", token]).exit_code == 2
    draft = json.loads(cli.invoke(app, [*suggest, "--approve", token]).stdout)
    notes = draft["field_review"]["fields"]
    assert [f["basis"] for f in notes] == ["model", "model", "conflict"]
    assert notes[0]["sample"] == "Alex Doe" and notes[2]["purpose"] == "unknown"
    assert draft["execution"] == "NOT_RUN" and hits == initial
    assert cli.invoke(app, [*suggest, "--approve", token]).exit_code == 2
    assert cli.invoke(app, [*args, "--approve", draft["approval"]]).exit_code == 2
    assert calls == [pre["send"]] and hits == initial
    result = cli.invoke(app, [*args, "--review", draft["review"], "--approve", draft["approval"]])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert "POST" not in hits and report["verified"] == 3
    reviewed = report["field_results"]
    assert reviewed["submission"] == "NOT_RUN" and reviewed["business_result"] == "INCONCLUSIVE"
    assert all(f["control_result"] == "PASS" and f["recovered"] for f in reviewed["fields"])
    root = folder.parent / report["id"]
    evidence = json.loads((root / report["history"][0]["run"] / "tour.json").read_bytes())
    check = evidence["runs"][0]["nodes"][0]["state"]["checks"][0]
    assert check["expected"]["recipe"] == "name" and check["actual"]["valid"]
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report
    changed = json.loads((root / "report.json").read_bytes())
    truncated = dict(changed, history=changed["history"][:-1])
    (root / "report.json").write_text(json.dumps(truncated))
    with pytest.raises(ValueError):
        verify_report(folder, sha, report["id"], fingerprint(truncated))
    changed["field_results"]["business_result"] = "PASS"
    (root / "report.json").write_text(json.dumps(changed))
    with pytest.raises(ValueError):
        verify_report(folder, sha, report["id"], fingerprint(changed))
    (root / "report.json").write_text(
        json.dumps({k: v for k, v in report.items() if k != "report_sha"})
    )
    (folder.parent / draft["review"].split(":")[0] / "advice.json").write_text("{}")
    with pytest.raises((KeyError, ValueError)):
        verify_report(folder, sha, report["id"], report["report_sha"])
    assert len(calls) == 1


def test_field_hints_stop_before_changed_autocomplete(tmp_path, site):
    origin, pages, hits = site
    pages["/"] = b'<input autocomplete="name" required>'
    folder, sha = discover(origin, tmp_path)
    draft = preview(folder, sha, 1, "forms", None, fields=True)
    note = draft["field_review"]["fields"][0]
    assert note["required"] and note["purpose"] == "name" and note["basis"] == "html"
    pages["/"] = b'<input autocomplete="email" required>'
    result = explore_map(folder, sha, 1, "forms", None, draft["approval"], fields=True)
    assert result["verified"] == result["operated"] == 0 and "POST" not in hits
    assert result["field_results"]["business_result"] == "INCONCLUSIVE"
    assert result["history"][0]["result"] == "UNTESTED"
    assert "control_changed" in result["history"][0]["gaps"]
    assert verify_report(folder, sha, result["id"], result["report_sha"]) == result


def test_offline_fields_budget_and_restoration(tmp_path, site):
    origin, pages, hits = site
    pages["/"] = (
        b'<form><input autocomplete="email" required>'
        b'<input autocomplete="name" maxlength="6"></form>'
    )
    folder, sha = discover(origin, tmp_path)
    draft = preview(folder, sha, 1, "forms", None, fields=True)
    notes = draft["field_review"]["fields"]
    assert notes[0]["sample"] == "testos@example.test" and "sample_gap" in notes[1]
    result = explore_map(folder, sha, 1, "forms", None, draft["approval"], fields=True)
    assert result["reason"] == "budget" and result["verified"] == 1 and "POST" not in hits
    assert [x["control_result"] for x in result["field_results"]["fields"]] == ["PASS", "NOT_RUN"]
    assert verify_report(folder, sha, result["id"], result["report_sha"]) == result


def test_context_clues_keep_labels_local_and_conflicts_unknown(tmp_path, site):
    origin, pages, hits = site
    pages["/"] = b"""<search><label>NotSent<input></label></search>
    <form><fieldset><input aria-label="NotSent" itemprop="price" inputmode="decimal">
    <input itemprop="email" autocomplete="tel">
    <input inputmode="numeric" placeholder="NotSent"></fieldset></form>"""
    folder, sha = discover(origin, tmp_path)
    draft = preview(folder, sha, 4, "forms", None, fields=True)
    notes = draft["field_review"]["fields"]
    assert [n["purpose"] for n in notes] == ["query", "amount", "unknown", "unknown"], notes
    assert [n["basis"] for n in notes] == ["context", "context", "conflict", "insufficient"]
    assert (
        notes[1]["context"]["name_source"] == "aria" and notes[1]["context"]["group"] == "fieldset"
    )
    assert "NotSent" not in str(notes)
    result = explore_map(folder, sha, 4, "forms", None, draft["approval"], fields=True)
    assert result["verified"] == 4 and result["field_results"]["submission"] == "NOT_RUN", result
    assert verify_report(folder, sha, result["id"], result["report_sha"]) == result
    assert "POST" not in hits


def test_context_drift_stops_before_fill(tmp_path, site):
    origin, pages, _ = site
    pages["/"] = b'<input itemprop="price">'
    folder, sha = discover(origin, tmp_path)
    draft = preview(folder, sha, 1, "forms", None, fields=True)
    pages["/"] = b'<input itemprop="quantity">'
    result = explore_map(folder, sha, 1, "forms", None, draft["approval"], fields=True)
    assert result["verified"] == 0 and result["operated"] == 0, result


def test_async_constraint_replay(tmp_path, site):
    origin, pages, hits = site
    pages["/"] = b"""<input type=checkbox onchange="
    document.body.setAttribute('aria-busy','true');
    setTimeout(()=>{b.max=this.checked?'8':'4';
    document.body.removeAttribute('aria-busy')},420)">
    <input type=number id=b min=1 max=4>"""
    folder, sha = discover(origin, tmp_path)
    first = path_run(folder, sha)
    assert [d["reason"] for d in first["dependencies"]] == ["constraints"], first
    second = path_run(folder, sha, first)
    assert second["verified"] == 1 and second["dependencies"][0]["replayed"], second
    assert set(hits) == {"/"}


def test_busy_control_never_grants_follow_up(tmp_path, site):
    origin, pages, hits = site
    pages["/"] = b"""<input type=checkbox onchange="
    document.body.setAttribute('aria-busy',String(this.checked));b.disabled=!this.checked">
    <input id=b disabled>"""
    folder, sha = discover(origin, tmp_path)
    result = path_run(folder, sha)
    assert result["verified"] == 0 and not result["dependencies"], result
    assert set(hits) == {"/"}


def test_local_clarification_cannot_expand_scope_or_override_declaration(tmp_path, site):
    origin, pages, hits = site
    pages["/"] = b"<form><input><input type=email><button>Send</button></form>"
    folder, sha = discover(origin, tmp_path)
    cli = CliRunner()
    args = ["ui-explore", str(folder), "--sha", sha, "--goal", "forms", "--fields"]
    clarify = [*args, "--purpose", "c1=amount", "--purpose", "c2=quantity"]
    before = list(hits)
    for bad in ("c1=name", "c3=amount", "c2=submit", "extra=approval"):
        assert cli.invoke(app, [*clarify, "--purpose", bad]).exit_code == 2
    assert cli.invoke(app, [*clarify, "--model"]).exit_code == 2
    review = cli.invoke(app, clarify)
    assert review.exit_code == 0, review.output
    pre = json.loads(review.stdout)
    a, b = pre["field_review"]["fields"]
    assert a["basis"] == "operator" and a["sample"] == "12.50"
    assert b["basis"] == "conflict" and b["purpose"] == "unknown"
    assert cli.invoke(app, [*args, "--approve", pre["approval"]]).exit_code == 2
    assert hits == before
    actual = cli.invoke(app, [*clarify, "--approve", pre["approval"]])
    assert actual.exit_code == 0, actual.output
    report = json.loads(actual.stdout)
    assert report["verified"] == 2 and "POST" not in hits
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report
    assert report["field_results"]["business_result"] == "INCONCLUSIVE"


def test_agent_context_reversible_loop_and_offline_verification(tmp_path, site, monkeypatch):
    from testos_cli import form_agent, ui_explore
    from testos_cli.project_scan import fingerprint

    origin, pages, hits = site
    pages["/"] = b"""<h1>New entry</h1><form>
    <label for="a">Unit price:</label><input id="a" placeholder="NeverExport">
    <fieldset><legend>Lines</legend><label for="b">Quantity</label><input id="b"></fieldset>
    <input type="password" value="PrivateWord">
    <input data-private aria-label="PrivateNote"><input type="hidden" value="Sensitive">
    <button>Send</button></form>"""
    folder, sha = discover(origin, tmp_path)
    cli = CliRunner()
    base = ["ui-explore", str(folder), "--sha", sha, "--goal", "forms"]
    args = [*base, "--collect-context", "--with-image"]
    before = list(hits)
    local = json.loads(cli.invoke(app, args).stdout)
    assert cli.invoke(app, [*args[:-1], "--approve", local["approval"]]).exit_code == 2
    assert hits == before
    result = cli.invoke(app, [*args, "--approve", local["approval"]])
    assert result.exit_code == 0, result.output
    got = json.loads(result.stdout)
    assert got["captions"] == {
        "c1": {"heading": "New entry", "label": "Unit price"},
        "c2": {"heading": "New entry", "label": "Quantity", "section": "Lines"},
    }
    assert cli.invoke(app, [*args, "--approve", local["approval"]]).exit_code == 2
    model = dict(model="fake", url="https://provider.invalid", secret="dummy")
    monkeypatch.setattr(ui_explore, "environment_model", lambda: model)
    calls = []

    def mock(base, config, body, headers):
        parts = body["messages"][1]["content"]
        data = json.loads(parts[0]["text"])
        assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
        assert all(
            s not in parts[0]["text"]
            for s in ["NeverExport", "PrivateWord", "Sensitive", "PrivateNote", "dummy", origin]
        )
        calls.append(data)
        if data["checked"]:
            assert data["checked"] == [
                dict(id="c2", purpose="quantity", state="restored", result="PASS")
            ]
            assert [o["id"] for o in data["available"]] == ["c1"]
            return '{"action":"c1","purpose":"amount","check":"numeric"}'
        return '{"action":"c2","purpose":"quantity","check":"numeric"}'

    monkeypatch.setattr(form_agent, "_request", mock)
    mode = [
        *base,
        "--agent-context",
        got["context"],
        "--with-image",
        "--model",
        "--limit",
        "2",
        "--focus",
        "quantity",
    ]
    pre = json.loads(cli.invoke(app, mode).stdout)
    assert pre["sharing"]["fields"]["c2"]["label"] == "Quantity" and not calls
    approval = ["--approve", pre["approval"]]
    assert cli.invoke(app, [*mode[:-1], "name", *approval]).exit_code == 2
    assert not calls
    out = cli.invoke(app, [*mode, *approval])
    assert out.exit_code == 0, out.output
    r = json.loads(out.stdout)
    assert r["model_decisions"] == r["verified"] == r["interpreted"] == 2
    assert r["submission"] == "NOT_RUN" and r["business_result"] == "INCONCLUSIVE"
    assert [s["trial"]["recipe"] for s in r["history"]] == ["quantity", "amount"]
    assert all(s["recovered"] for s in r["history"]) and set(hits) == {"/"}
    assert cli.invoke(app, [*mode, *approval]).exit_code == 2
    assert len(calls) == 2
    before = list(hits)
    assert verify_report(folder, sha, r["id"], r["report_sha"]) == r
    assert len(calls) == 2 and hits == before
    report = folder.parent / r["id"] / "report.json"
    stored = report.read_bytes()
    altered = json.loads(stored)
    altered["submission"] = "PASS"
    report.write_text(json.dumps(altered))
    with pytest.raises(ValueError):
        verify_report(folder, sha, r["id"], fingerprint(altered))
    report.write_bytes(stored)
    proof = report.parent / "001-agent.json"
    proof.write_text("{}")
    with pytest.raises(ValueError):
        verify_report(folder, sha, r["id"], r["report_sha"])
    (folder.parent / got["local"] / "viewport.png").write_bytes(b"changed")
    assert cli.invoke(app, mode).exit_code == 2
    assert len(calls) == 2 and hits == before


def test_form_agent_rejects_bad_choice_and_preserves_stop(tmp_path, site, monkeypatch):
    from testos_cli import form_agent

    origin, pages, hits = site
    pages["/"] = b'<input aria-label="Name"><button>Other</button>'
    folder, sha = discover(origin, tmp_path)
    model = dict(model="fake", url="https://provider.invalid", secret="")
    args = (folder, sha, 2, "forms", model)
    for reply, reason in [
        ('{"action":"stop","purpose":"unknown","check":"unknown"}', "stopped"),
        ('{"action":"c2","purpose":"name","check":"readback"}', "invalid_or_unavailable_decision"),
        (
            '{"action":"c1","purpose":"name","check":"readback","value":"NEVER_EXPORT"}',
            "invalid_or_unavailable_decision",
        ),
        ("bad_json", "invalid_or_unavailable_decision"),
    ]:

        def mock(*_, value=reply):
            return value

        monkeypatch.setattr(form_agent, "_request", mock)
        before = list(hits)
        draft = preview(*args, agent_context="anonymous")
        assert draft["sharing"]["fields"] == {"c1": dict(id="c1", type="text", required=False)}
        report = explore_map(*args, draft["approval"], agent_context="anonymous")
        assert (
            report["reason"] == reason and not report["operated"] and report["model_decisions"] == 1
        )
        assert verify_report(folder, sha, report["id"], report["report_sha"]) == report
        assert "NEVER_EXPORT" not in json.dumps(report) and hits == before


def test_form_agent_rejects_caption_drift(tmp_path, site, monkeypatch):
    from testos_cli import form_agent
    from testos_cli.form_context import capture_context
    from testos_cli.ui_explore import scope

    origin, pages, hits = site
    pages["/"] = b"<h1>Stock</h1><input aria-label='Quantity'>"
    folder, sha = discover(origin, tmp_path)
    plan, grant = scope(folder, sha, 1, "forms", None)
    cap = capture_context(folder, plan, grant, False)
    ref = capture_context(folder, plan, grant, False, cap["approval"])["context"]
    model = dict(model="fake", url="https://provider.invalid", secret="")
    args = (folder, sha, 1, "forms", model)
    draft = preview(*args, agent_context=ref)

    def mock(*_):
        pages["/"] = b"<h1>Prices</h1><input aria-label='Quantity'>"
        return '{"action":"c1","purpose":"quantity","check":"numeric"}'

    monkeypatch.setattr(form_agent, "_request", mock)
    report = explore_map(*args, draft["approval"], agent_context=ref)
    assert report["reason"] == "incomplete" and not report["operated"]
    assert report["history"][0]["gaps"] and report["verified"] == 0
    assert verify_report(folder, sha, report["id"], report["report_sha"]) == report


def test_resume_agent_requires_reapproval_and_skips_completed_fields(tmp_path, site, monkeypatch):
    from testos_cli import form_agent
    from testos_cli.form_context import capture_context
    from testos_cli.ui_explore import coverage_report, scope

    origin, pages, hits = site
    pages["/"] = b"<input aria-label='Quantity'><input aria-label='Price'>"
    folder, sha = discover(origin, tmp_path)
    plan, grant = scope(folder, sha, 1, "forms", None)
    cap = capture_context(folder, plan, grant, False)
    ref = capture_context(folder, plan, grant, False, cap["approval"])["context"]
    model = dict(model="fake", url="https://provider.invalid", secret="")
    args = (folder, sha, 2, "forms", model)
    calls = []

    def mock(base, cfg, body, headers):
        data = json.loads(body["messages"][1]["content"])
        calls.append(data)
        if len(calls) == 1:
            return '{"action":"c1","purpose":"quantity","check":"numeric"}'
        if len(calls) == 2:
            return '{"action":"c1","purpose":"name","check":"readback"}'
        assert data["checked"] == [
            dict(id="c1", purpose="quantity", result="PASS", state="restored")
        ]
        assert [x["id"] for x in data["available"]] == ["c2"]
        return '{"action":"c2","purpose":"amount","check":"numeric"}'

    monkeypatch.setattr(form_agent, "_request", mock)
    pre = preview(*args, agent_context=ref)
    old = explore_map(*args, pre["approval"], agent_context=ref)
    assert old["agent_turns"][-1]["error"] == "invalid_action" and old["verified"] == 1
    source = old["id"] + ":" + old["report_sha"]
    replay = (folder, sha, 1, "forms", model)
    mode = dict(agent_context=ref, resume_agent=source)
    with pytest.raises(ValueError):
        preview(*replay, focus="name", **mode)
    with pytest.raises(ValueError):
        explore_map(*replay, pre["approval"], **mode)
    extra = preview(*replay, **mode)
    assert [a["id"] for a in extra["actions"]] == ["c2"] and len(calls) == 2
    second = explore_map(*replay, extra["approval"], **mode)
    assert second["verified"] == 1 and second["model_decisions"] == 1 and len(calls) == 3
    also = second["id"] + ":" + second["report_sha"]
    assert coverage_report(folder, sha, [source, also])["verified"] == 2
    with pytest.raises(ValueError):
        preview(*replay, agent_context=ref, resume_agent=also)
    (folder.parent / old["id"] / "002-agent.json").write_text("{}")
    with pytest.raises(ValueError):
        verify_report(folder, sha, second["id"], second["report_sha"])
    assert set(hits) == {"/"} and len(calls) == 3


@pytest.mark.parametrize("case", ["issue_first", "issue_last", "drift", "broken"])
def test_agent_rechecks_label_on_exact_anon_field(tmp_path, site, case):
    from testos_cli import ui_agent
    from testos_gui.tour import DEFAULT_AXE

    if not Path(os.getenv("TESTOS_AXE_PATH", DEFAULT_AXE)).is_file():
        pytest.skip("requires pinned axe-core")
    origin, pages, hits = site
    ok = b"<label>PRIVATE<input></label>"
    issue = b'<input id="sample">'
    if case == "broken":
        issue = b"""<input id="sample" oninput="if(this.value)this.value='0'">"""
    pages["/"] = (
        b'<form method="post"><input type=hidden><button>PRIVATE</button>'
        + (issue + ok if case == "issue_first" else ok + issue)
        + b'<input id="secret"></form>'
    )
    folder, sha = discover(origin, tmp_path, axe=True)
    args = (folder, sha, "forms", 1, "anonymous")
    with pytest.raises(ValueError):
        ui_agent.preview(folder, sha, "mixed", 1)
    with pytest.raises(ValueError):
        preview(folder, sha, 1, "forms", None)
    draft = ui_agent.preview(*args)
    assert hits == ["/"]
    agent = ui_agent.Session(*args, draft["approval"])
    offer = agent.call()
    assert "PRIVATE" not in str(offer) and "secret" not in str(offer)
    assert len(offer["available"]) == 2
    (target,) = [a for a in offer["available"] if a.get("finding") == "label"]
    action = next(a for a in draft["actions"] if a["id"] == target["id"])
    assert action["ordinal"] == (1 if case == "issue_first" else 2)
    if case == "drift":
        pages["/"] = pages["/"].replace(issue, b'<input id="sample" aria-label="fixed">')
    done = agent.call(dict(turn=offer["turn"], action=target["id"]))
    assert done["submission"] == "NOT_RUN" and done["business_result"] == "INCONCLUSIVE"
    report = verify_report(folder, sha, done["run"], done["report_sha"])
    (observed,) = report["history"]
    (evidence,) = done["evidence"]
    if case == "drift":
        assert observed["result"] == "UNTESTED" and not observed["operated"]
        assert "label_observation_changed" in observed["gaps"]
        assert evidence["observations"]["label_finding"] == "CHANGED"
        assert done["checked"][0]["label_finding"] == "CHANGED"
        from testos_cli.ui_map import load_map

        run = folder.parent / done["run"] / observed["run"]
        raw = (run / "tour.json").read_bytes()
        altered = json.loads(raw)
        altered["runs"][0]["nodes"][0]["state"]["checks"][0]["executed"] = True
        payload = json.dumps(altered).encode()
        (run / "tour.json").write_bytes(payload)
        try:
            with pytest.raises(ValueError, match="Label observation changed"):
                load_map(run, hashlib.sha256(payload).hexdigest())
        finally:
            (run / "tour.json").write_bytes(raw)
    else:
        assert observed["result"] == ("FAIL" if case == "broken" else "PASS")
        assert observed["operated"] and observed["recovered"]
        assert evidence["observations"]["label_finding"] == "REVIEW"
        assert evidence["observations"]["retained_trial_value"] == (case != "broken")
    assert set(hits) == {"/"}


def test_agent_adjusts_declared_text_sample_without_sharing_it(tmp_path, site):
    from testos_cli import ui_agent

    origin, pages, hits = site
    pages["/"] = b'<input autocomplete="name" maxlength="6" required>'
    folder, sha = discover(origin, tmp_path)
    args = (folder, sha, "forms", 1, "anonymous")
    previewed = ui_agent.preview(*args)
    session = ui_agent.Session(*args, previewed["approval"])
    offer = session.call()
    (card,) = offer["available"]
    assert card["declared_purpose"] == "name" and card["maximum_length"] == 6
    result = session.call(dict(turn=offer["turn"], action=card["id"]))
    assert result["checked"][0]["sample_status"] == "length_adjusted"
    assert result["evidence"][0]["observations"]["retained_trial_value"] is True
    assert result["checked"][0]["recovered"] and "Alex" not in str([offer, result])
    assert set(hits) == {"/"} and result["submission"] == "NOT_RUN"
    assert verify_report(folder, sha, result["run"], result["report_sha"])["verified"] == 1


def test_external_agent_choices_restoration_and_missing_receipt(tmp_path, site):
    from testos_cli import ui_agent
    from testos_cli.form_context import capture_context
    from testos_cli.ui_explore import coverage_report, scope

    origin, pages, hits = site
    pages["/"] = b"""<form><label for=a>Unit price</label><input id=a>
    <label for=b>Quantity</label><input id=b>
    <input type=password value=PrivateWord><button>Submit</button></form>"""
    folder, sha = discover(origin, tmp_path)
    plan, initial = scope(folder, sha, 1, "forms", None)
    args = folder, plan, initial, False
    cap = capture_context(*args, capture_context(*args)["approval"])["context"]
    before = list(hits)
    anon = ui_agent.preview(folder, sha, "forms", 2)
    assert "Quantity" not in str(anon["sharing"])
    base = (folder, sha, "forms", 2, cap)
    grant = ui_agent.preview(*base)["approval"]
    with pytest.raises(ValueError):
        ui_agent.Session(*base, anon["approval"])
    session = ui_agent.Session(*base, grant)
    with pytest.raises(FileExistsError):
        ui_agent.Session(*base, grant)
    start = session.call()
    assert session.call() == start
    assert [c["label"] for c in start["available"]] == ["Unit price", "Quantity"]
    assert start["available"][0]["peers"]
    assert start["available"][0]["group"] == start["available"][1]["group"]
    assert all(s not in str(start) for s in ("PrivateWord", origin, "Submit", str(folder)))
    pick = dict(turn=start["turn"], action="c2", purpose="quantity")
    for changed in (
        dict(action="c9"),
        dict(purpose="arbitrary"),
        dict(value="arbitrary"),
        dict(script="submit"),
        dict(turn="stale"),
    ):
        assert session.call({**pick, **changed})["status"] == "REJECTED"
    assert hits == before
    second = session.call(pick)
    assert second["status"] == "READY"
    assert second["verified"] == 1 and second["checked"][0]["purpose"] == "quantity"
    assert [f["id"] for f in second["available"]] == ["c1"]
    before = list(hits)
    assert session.call(pick)["status"] == "REJECTED" and hits == before
    end = session.call(dict(turn=second["turn"], action="c1", purpose="amount"))
    assert end["reason"] == "exhausted" and end["verified"] == 2
    assert end["business_result"] == "INCONCLUSIVE" and end["submission"] == "NOT_RUN"
    assert all(x["recovered"] for x in end["checked"]) and end["unverified"] == 2
    before = list(hits)
    assert session.call(pick) == end and hits == before
    report = verify_report(folder, sha, end["run"], end["report_sha"])
    assert report["model_decisions"] == 0 and report["external_actions"] == 2
    assert [r["trial"]["recipe"] for r in report["history"]] == ["quantity", "amount"]
    assert coverage_report(folder, sha, [end["run"] + ":" + end["report_sha"]])["verified"] == 2
    (session.root / "001-execution.json").write_text("{}")
    with pytest.raises((KeyError, ValueError)):
        verify_report(folder, sha, end["run"], end["report_sha"])
    assert session.call()["status"] == "INCOMPLETE" and hits == before


@pytest.mark.parametrize("mode", ["stop", "drift", "expired", "missing", "budget"])
def test_external_agent_stops_closed(tmp_path, site, mode, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from testos_cli import ui_agent

    origin, pages, hits = site
    pages["/"] = b"<input type=checkbox><input>"
    folder, sha = discover(origin, tmp_path)
    limit = 1 if mode == "budget" else 2
    args = folder, sha, "mixed", limit, "anonymous"
    approved = ui_agent.preview(*args)
    session = ui_agent.Session(*args, approved["approval"])
    start = session.call()
    before = list(hits)
    if mode == "expired":

        class Later(datetime):
            @classmethod
            def now(cls, tz=UTC):
                return datetime.now(tz) + timedelta(hours=1)

        monkeypatch.setattr(ui_agent, "datetime", Later)
    if mode == "drift":
        pages["/"] = b"<button>Changed</button>"
    if mode == "missing":
        (session.root / "001-context.json").write_text("{}")
    choice = dict(turn=start["turn"], action="stop" if mode == "stop" else "c1")
    end = session.call(choice)
    if mode in ("expired", "missing"):
        assert end["status"] == "INCOMPLETE" and hits == before
        assert not (session.root / "001-claim.json").exists()
        return
    assert end["status"] == "FINISHED" and not end["available"]
    assert end["business_result"] == "INCONCLUSIVE"
    if mode == "budget":
        assert end["reason"] == "budget" and end["verified"] == 1
    elif mode == "stop":
        assert end["reason"] == "stopped" and hits == before
    else:
        assert end["reason"] == "incomplete" and not end["checked"][0]["operated"]
    assert session.call(choice) == end
    assert verify_report(folder, sha, end["run"], end["report_sha"])["reason"] == end["reason"]


def test_external_followup_revalidates_parent_and_readonly_result(tmp_path, site, monkeypatch):
    import asyncio
    import subprocess

    from testos_cli import ui_agent
    from testos_cli.mcp_server import create_server
    from testos_cli.ui_explore import coverage_report

    pytest.importorskip("mcp")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    origin, pages, hits = site
    pages["/"] = b"""<form><input type=checkbox><input aria-label="private note"
        oninput="if(this.value)this.value='wrong'"></form>"""
    folder, sha = discover(origin, tmp_path / "artifacts")
    args = folder, sha, "forms", 1, "anonymous"
    cmd = ["ui-agent", str(folder), "--sha", sha, "--goal", "forms", "--limit", "1"]
    start = json.loads(CliRunner().invoke(app, cmd).stdout)
    first = ui_agent.Session(*args, start["approval"])
    before = first.call()
    row = first.call(dict(action="c1", turn=before["turn"]))
    ref = row["run"] + ":" + row["report_sha"]
    assert row["reason"] == "budget"
    follow = ui_agent.preview(*args, after=ref)
    assert list(follow["sharing"]) == ["c2"]
    with pytest.raises(ValueError):
        ui_agent.preview(folder, sha, "mixed", 1, after=ref)
    with pytest.raises(ValueError):
        ui_agent.Session(*args, follow["approval"])
    second = ui_agent.Session(*args, follow["approval"], after=ref)
    msg = second.call()
    assert second.call(dict(turn=msg["turn"], action="c1"))["status"] == "REJECTED"
    finish = second.call(dict(turn=msg["turn"], action="c2"))
    assert finish["reason"] == "failed"
    end = finish["run"] + ":" + finish["report_sha"]
    with pytest.raises(ValueError):
        ui_agent.preview(*args, after=end)
    previous = list(hits)
    with monkeypatch.context() as local:
        local.chdir(tmp_path)
        relative = folder.relative_to(tmp_path)
        refs = [ref]
        baseline = coverage_report(relative, sha, refs)
        refs.append(end)
        coverage = coverage_report(relative, sha, refs)
        assert baseline["histories"] == [ref] and coverage["histories"] == [ref, end]
        summary = ui_agent.result_summary(relative, sha, finish["run"], finish["report_sha"])
        assert summary["failed"] == 1
    assert coverage["verified"] == 2 and coverage["failed"] == 1
    mcp = create_server(
        project=tmp_path, local_only=True, measurement=f"session:{folder.name}:{sha}:{end}"
    )
    assert [t.name for t in asyncio.run(mcp.list_tools())] == ["get_ui_check_result"]
    _, result = asyncio.run(mcp.call_tool("get_ui_check_result", {}))
    assert result["checks"][0]["observations"]["retained_trial_value"] is False
    assert result["checks"][0]["recovered"] and result["submission"] == "NOT_RUN"
    assert all(s not in str(result) for s in (origin, "private note", "wrong", "testos"))
    (first.root / "001-claim.json").write_text("{}")
    _, changed = asyncio.run(mcp.call_tool("get_ui_check_result", {}))
    assert changed["status"] == "INCOMPLETE" and changed["business_result"] == "INCONCLUSIVE"
    assert hits == previous


def path_session(folder, sha, parent=None):
    from testos_cli import ui_agent

    follow = parent["run"] + ":" + parent["report_sha"] if parent else ""
    args = (folder, sha, "paths", 2, "anonymous")
    cmd = ["ui-agent", str(folder), "--sha", sha, "--goal", "paths", "--limit", "2"]
    if follow:
        cmd.extend(["--follow", follow])
    reply = CliRunner().invoke(app, cmd)
    assert reply.exit_code == 0, reply.stdout
    draft = json.loads(reply.stdout)
    assert draft["approval"], draft
    session = ui_agent.Session(*args, draft["approval"], follow=follow)
    offer = session.call()
    assert len(offer["available"]) == 1, offer
    key = offer["available"][0]["id"]
    assert (
        session.call(dict(turn=offer["turn"], action=key, purpose="name"))["status"] == "REJECTED"
    )
    assert session.call() == offer
    return session, offer


def test_external_paths_nested_control_and_replay(tmp_path, site):
    from testos_cli import ui_agent
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<button type=button aria-controls=w onclick="w.showModal()">open</button>
    <dialog id=w><input type=checkbox onchange="field.disabled=!this.checked">
    <input id=field disabled required minlength=3 maxlength=10>
    <input type=password value="NeverReturn"><form><button>SubmitNow</button></form></dialog>"""
    folder, sha = discover(origin, tmp_path)
    refs = []
    result = None
    for depth in range(3):
        before = list(hits)
        session, offer = path_session(folder, sha, result)
        assert before == hits
        card = offer["available"][0]
        assert card["prerequisites"] == ["dialog_open", "checkbox"][:depth]
        assert card["changes"] == ["revealed", "enabled"][:depth]
        assert card["gestures"] == depth + 1 and offer["max_gestures"] == 2 * (depth + 1)
        result = session.call(dict(action=card["id"], turn=offer["turn"]))
        assert result["verified"] == 1 and result["dynamic_verified"] == 0, result
        assert result["review_required"] == (depth < 2)
        assert result["reason"] == "exhausted" and not result["available"]
        assert result["submission"] == "NOT_RUN" and result["business_result"] == "INCONCLUSIVE"
        assert result["evidence"][0]["operated"] and result["evidence"][0]["recovered"]
        assert sum(e["replayed"] for e in result["changes"]) == depth
        assert all(
            s not in str([offer, result]) for s in ("NeverReturn", "SubmitNow", origin, str(folder))
        )
        refs.append(result["run"] + ":" + result["report_sha"])
        if depth == 0:
            assert result["excluded_effects"].get("form_action") == 1
            with pytest.raises(ValueError):
                ui_agent.preview(folder, sha, "forms", 2, follow=refs[-1])
            with pytest.raises(ValueError):
                ui_agent.preview(folder, sha, "paths", 2, after=refs[-1])
            with pytest.raises(ValueError):
                ui_agent.Session(
                    folder, sha, "paths", 2, "anonymous", session.approval, follow=refs[-1]
                )
    assert set(hits) == {"/"}
    assert coverage_report(folder, sha, refs)["verified"] == 3
    with pytest.raises(ValueError):
        ui_agent.preview(folder, sha, "paths", 2, follow=refs[-1])
    before = list(hits)
    (folder.parent / refs[0].split(":")[0] / "001-execution.json").write_text("{}")
    assert session.call()["status"] == "INCOMPLETE" and hits == before


@pytest.mark.parametrize("drift", [False, True])
def test_external_paths_dynamic_or_changed_target(tmp_path, site, drift):
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<div id=fields></div><input type=checkbox onchange="fields.replaceChildren(
    ...(this.checked?[document.createElement('input')]:[]))"><button>ignored</button>"""
    folder, sha = discover(origin, tmp_path)
    first, offer = path_session(folder, sha)
    source = first.call(dict(turn=offer["turn"], action=offer["available"][0]["id"]))
    second, follow = path_session(folder, sha, source)
    assert follow["available"][0]["dynamic"]
    if drift:
        pages["/"] = pages["/"].replace(b"createElement('input')", b"createElement('textarea')")
    target = second.call(dict(turn=follow["turn"], action=follow["available"][0]["id"]))
    assert target["verified"] == 0 and target["dynamic_verified"] == int(not drift), target
    assert target["evidence"][0]["operated"] is not drift
    assert target["reason"] == ("incomplete" if drift else "exhausted")
    refs = [r["run"] + ":" + r["report_sha"] for r in (source, target)]
    assert coverage_report(folder, sha, refs)["verified"] == 1
    assert set(hits) == {"/"}


def test_external_path_cli_to_stdio_uses_reviewed_parent(tmp_path, site):
    import asyncio
    import sys

    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from testos_cli.ui_explore import coverage_report

    origin, pages, hits = site
    pages["/"] = b"""<input type=checkbox onchange="child.disabled=!this.checked">
        <input id=child disabled aria-label="DoNotShare" minlength=2 maxlength=6>"""
    folder, sha = discover(origin, tmp_path)
    parent = path_run(folder, sha)
    ref = next_ref(parent)
    assert parent["dependencies"][0]["reason"] == "enabled"
    cmd = [
        "ui-agent",
        str(folder),
        "--sha",
        sha,
        "--goal",
        "paths",
        "--follow",
        ref,
        "--limit",
        "1",
    ]
    before = list(hits)
    previewed = json.loads(CliRunner().invoke(app, cmd).stdout)
    env = {k: os.environ[k] for k in ("PLAYWRIGHT_BROWSERS_PATH",) if k in os.environ}
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-B", "-m", "testos_cli.main", *cmd, "--approve", previewed["approval"]],
        env=env,
    )

    async def invoke():
        async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
            init = await client.initialize()
            assert "checks paths" in init.instructions
            assert {t.name for t in (await client.list_tools()).tools} == {
                "observe_ui",
                "try_control",
            }
            observation = await client.call_tool("observe_ui", {})
            msg = json.loads(observation.content[0].text)
            assert msg["available"][0]["prerequisites"] == ["checkbox"]
            assert hits == before and "DoNotShare" not in str(msg)
            selection = dict(turn=msg["turn"], action=msg["available"][0]["id"])
            res = await client.call_tool("try_control", dict(decision=selection))
            assert not res.isError
            return json.loads(res.content[0].text)

    result = asyncio.run(invoke())
    assert result["verified"] == 1 and result["changes"][0]["replayed"]
    assert result["checked"][0]["recovered"] and "DoNotShare" not in str(result)
    follow = result["run"] + ":" + result["report_sha"]
    assert coverage_report(folder, sha, [ref, follow])["verified"] == 2
    assert set(hits) == {"/"}
