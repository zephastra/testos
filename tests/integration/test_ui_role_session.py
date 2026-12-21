"""Local role sessions: reject missing authorization, drift, stale identity and hidden links."""

import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from testos_cli.main import app
from testos_cli.ui_map import load_map, propose
from testos_cli.ui_tour import execute, pin_map, signature
from testos_gui.session import START
from testos_gui.tour import Tour
from typer.testing import CliRunner

browser = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium"
)


@pytest.fixture
def site():
    log = []
    modes = {"fail": "", "cookie": ""}

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path
            log.append(path)
            status = 200
            role = "member"
            body = b""
            if path == START:
                assert not self.headers.get("Cookie")
                status = 204
                if modes["fail"] == "login":
                    role = "guest"
                modes["cookie"] = "local=" + secrets.token_hex(18)
            elif self.headers.get("Cookie") != modes["cookie"]:
                status = 401
            elif path == "/":
                body = (
                    b'<h1>Application</h1><input type="search"><a href="/restricted-view">No</a>'
                    + (b'<a href="/icon.png">Image</a>' * 155)
                    + b'<a href="/first">First</a><a href="/later">Later</a>'
                )
            else:
                body = b"<h1>More</h1>"
                if path == "/first":
                    if modes["fail"] == "expired":
                        status = 401
                    if modes["fail"] == "wrong":
                        role = "other"
                    if modes["fail"] == "redirect":
                        status = 302
            if modes["fail"] == "blocked" and path == "/":
                body += b'<img src="/unknown.png">'
            self.send_response(status)
            self.send_header("X-TestOS-Role", role)
            if path == START:
                self.send_header("Set-Cookie", modes["cookie"] + "; HttpOnly; Path=/")
            if status == 302:
                self.send_header("Location", "/restricted-view")
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield (
            dict(
                origin=f"http://127.0.0.1:{server.server_port}",
                pages=["/"],
                discover=True,
                explore="state-v1",
                data_revision="fixture",
                session=dict(role="member", routes=["/", "/first", "/later", "/unlinked"]),
            ),
            log,
            modes,
        )
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_scope_is_frozen_and_cannot_use_screenshots(site):
    raw, _, _ = site
    plan = Tour.model_validate(raw)
    for change in (
        dict(pages=["/restricted-view"]),
        dict(assets=["/first"]),
        dict(pixels=True),
        dict(discover=False),
        dict(data_revision="unspecified"),
        dict(session=dict(role="member", routes=["/", START])),
        dict(session=dict(role="member", routes=["/"], password="x")),
    ):
        with pytest.raises(ValueError):
            Tour.model_validate({**raw, **change})
    other = Tour.model_validate({**raw, "session": dict(role="guest", routes=["/"])})
    assert signature(plan, False) != signature(other, False)
    assert "session" not in Tour.model_validate({**raw, "session": None}).model_dump()


@browser
def test_approved_cli_gets_fresh_isolated_role_and_reuses_it(tmp_path, site):
    raw, log, modes = site
    plan, _ = pin_map(Tour.model_validate(raw))
    path = tmp_path / "entry.json"
    path.write_text(plan.model_dump_json())
    cli = CliRunner()
    args = ["ui-tour", "--plan", str(path), "--evidence-dir", str(tmp_path)]
    sha = signature(plan, False)
    assert sha in cli.invoke(app, args).output
    assert cli.invoke(app, args + ["--approve", sha]).exit_code == 2
    assert cli.invoke(app, args + ["--test-session", "--approve", "0" * 64]).exit_code == 2
    assert log == []
    result = cli.invoke(app, args + ["--test-session", "--approve", sha])
    # 155 consecutive inline links intentionally cause horizontal overflow.
    assert result.exit_code == 1 and "REVIEW" in result.output, result.output
    folder = next(tmp_path.glob("tour-*"))
    _, data = load_map(folder, result.output.split("SHA256 ")[1].split()[0])
    assert any(x["rule"] == "UI-008" for x in data["findings"])
    assert log == [START, "/"]
    previous = modes["cookie"]
    proposal, _ = propose(plan, data, "pages")
    assert proposal.pages == ["/", "/first", "/later"]
    assert data["runs"][0]["nodes"][0]["state"]["outside_role_count"] == 2
    for file in folder.iterdir():
        assert previous.encode() not in file.read_bytes()
        assert b"restricted-view" not in file.read_bytes()
    folder, _, sha = execute(proposal, tmp_path, "", allow_session=True)
    _, latest = load_map(folder, sha)
    assert latest["coverage"]["loaded"] == 3
    assert log == [START, "/", START, "/", "/first", "/later"]
    assert modes["cookie"] != previous
    assert latest["runs"][0]["session"]["documents"] == 3
    assert not latest["gaps"]
    from testos_cli.ui_map import summary

    assert summary(latest)["inventory"]["role_routes"] == 4
    assert summary(latest)["inventory"]["unvisited_role_routes"] == 1
    # Even with a recomputed file checksum, missing identity evidence is invalid.
    from testos_cli.ui_report import fingerprint

    del latest["runs"][0]["session"]
    payload = json.dumps(latest).encode()
    (folder / "tour.json").write_bytes(payload)
    with pytest.raises(ValueError):
        load_map(folder, fingerprint(payload))


@browser
@pytest.mark.parametrize("mode", ["expired", "wrong", "login", "redirect"])
def test_role_failure_stops_before_later_page(site, tmp_path, mode):
    raw, log, modes = site
    modes["fail"] = mode
    plan, _ = pin_map(Tour.model_validate({**raw, "pages": ["/", "/first", "/later"]}))
    folder, _, sha = execute(plan, tmp_path, "", allow_session=True)
    _, data = load_map(folder, sha)
    assert data["status"] == "INCOMPLETE" and data["coverage"]["verified"] == 0
    assert log == ([START] if mode == "login" else [START, "/", "/first"])
    assert data["runs"][0]["session"]["failure"]
    assert data["coverage"]["loaded"] == int(mode != "login")
    assert 2 in data["runs"][0]["unreached"]
    with pytest.raises(ValueError):
        propose(plan, data, "checks")
    assert "session" in json.loads((folder / "plan.json").read_bytes())


@browser
def test_unlisted_resource_stops_authenticated_collection(site, tmp_path):
    raw, log, modes = site
    modes["fail"] = "blocked"
    plan, _ = pin_map(Tour.model_validate({**raw, "pages": ["/", "/first"]}))
    folder, _, sha = execute(plan, tmp_path, "", allow_session=True)
    _, data = load_map(folder, sha)
    assert data["status"] == "INCOMPLETE"
    assert data["runs"][0]["session"]["failure"] == "session_resource_incomplete"
    assert data["coverage"]["operated"] == 0 and log == [START, "/"]
    assert b"unknown.png" not in (folder / "tour.json").read_bytes()
    with pytest.raises(ValueError):
        propose(plan, data, "assets")


def test_no_implicit_login_from_ordinary_clients(site):
    from testos_cli.ui_client import prepare

    with pytest.raises(ValueError):
        prepare(dict(session=site[0]["session"], url=site[0]["origin"] + "/"))
    assert not site[1]
