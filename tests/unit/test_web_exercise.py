"""Small regression cases for the public-copy transport, independent checks and replay."""

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest
import typer
from testos_cli import local_fixture
from testos_cli import web_exercise as cli
from testos_contracts.web_exercise import Decision, Exercise
from testos_gui.web_exercise import Local
from testos_kernel.web_exercise import Lifecycle, Stop, verdict


def plan(**extra):
    base = dict(
        disposable_public_copy=True,
        fixture="0" * 32,
        port=44111,
        listing="/all",
        create="/new",
        update="/item/{id}",
        delete="/remove/{id}",
        table="items",
        key="pk",
        value="caption",
    )
    return Exercise.model_validate({**base, **extra})


@pytest.mark.parametrize(
    "invalid",
    [
        dict(origin="https://example.org"),
        dict(key="pk;"),
        dict(disposable_public_copy=1),
        dict(disposable_public_copy=False),
        dict(delete="/remove/1"),
        dict(update="//other/{id}"),
        dict(assets="/"),
        dict(reads=["/all?x=1#frag"]),
        dict(steps=41),
        dict(creation="any"),
    ],
)
def test_input_is_not_authority(invalid):
    with pytest.raises(ValueError):
        plan(**invalid)


@pytest.mark.parametrize(
    "bad",
    [
        dict(op="click", id=True),
        dict(op="click", id=1, url="/new"),
        dict(op="check", id=1),
        dict(op="fill", id=3, sample="a@example.org"),
        dict(op="click", id=4, effect="export"),
        dict(op="fill", id=2, sample="Text", effect="create"),
    ],
)
def test_no_raw_page_commands(bad):
    with pytest.raises(ValueError):
        Decision.model_validate(bad)


def test_route_budget_and_ownership():
    net = Local(plan(reads=["/all?page=last"]))

    def send(path, body=b"a=nonce", method="POST"):
        return net.permit(
            dict(
                url=net.origin + path,
                method=method,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ),
            "Document",
            body,
        )

    assert send("/all?page=last", b"", "GET") == "read"
    assert not send("/all?page=first", b"", "GET")
    assert not send("/new")
    assert not send("/remove/17", b"", "GET")
    net.armed = ("create", "nonce")
    for body in (b"a=wrong", b"a=nonce&a=foo", b"a=nonce&b=nonce"):
        assert not send("/new", body)
    assert send("/new") == "create"
    assert not send("/new")
    net.own(17)
    net.armed = ("delete", "")
    assert not send("/remove/18", b"")
    assert not send("/remove/17?all=1", b"")
    assert not send("/item/17")
    assert send("/remove/17", b"") == "delete"
    assert not send("/remove/17", b"")
    assert net.trace == ["create", "delete"]


def test_key_encoding_is_explicit():
    net = Local(plan(key_encoding="base64url-json-tuple"))
    with pytest.raises(Stop):
        net.own(1)
    net.sent.add("create")
    net.own(1)
    assert net.routes["update"] == "/item/WzFd"
    assert "/item/1" not in net.pages


def test_unchanged_projection_and_check_required():
    flow = Lifecycle("test")
    flow.prepare(Decision(op="fill", id=2, sample="Alpha"), [])
    rows = [(10, flow.draft)]
    flow.committed("create", rows)
    with pytest.raises(Stop, match="reload_required"):
        flow.prepare(Decision(op="click", id=5), rows)
    flow.checked(True, False, rows)
    with pytest.raises(Stop, match="record_changed"):
        flow.prepare(Decision(op="click", id=5), [(9, flow.current)])
    flow.prepare(Decision(op="fill", id=1, sample="Beta"), rows)
    with pytest.raises(Stop, match="storage_mismatch"):
        flow.committed("update", [(11, flow.draft)])


def test_missing_status_or_recovery_prevents_pass():
    data = dict(
        stop="",
        sent=["create", "update", "delete"],
        pending=0,
        gaps={},
        errors={},
        restoration="RESTORED",
        checks=[],
        statuses={},
        map=[],
    )
    for effect in data["sent"]:
        data["map"].extend(
            [dict(decision=dict(op="click", effect=effect)), dict(decision=dict(op="check"))]
        )
        data["checks"].append(dict(action=effect, display=True, storage=True))
        data["statuses"][effect] = 302
    assert verdict(data) == "PASS"
    for change in (
        dict(pending=1),
        dict(gaps={"lost": 1}),
        dict(statuses={}),
        dict(map=[]),
        dict(restoration="REQUIRED"),
        dict(checks=[]),
    ):
        assert verdict({**data, **change}) == "INCONCLUSIVE"


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="needs Chromium")
@pytest.mark.parametrize("fault", ["wrong_value", "lost_agent", "normal"])
def test_exercise_on_managed_copy(tmp_path, monkeypatch, capsys, fault):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "projects"))
    src = tmp_path / "empty.sqlite"
    with closing(sqlite3.connect(src)) as db:
        db.execute("CREATE TABLE items(pk INTEGER PRIMARY KEY,caption text)")
    seed = local_fixture.create(tmp_path, src, "")
    key = local_fixture.create(tmp_path, src, seed["digest"])["fixture"]
    copy = local_fixture.Fixture(tmp_path, key)
    calls = []

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            with closing(sqlite3.connect(copy.work)) as db:
                row = db.execute("SELECT caption FROM items").fetchone()
            html = "<link rel=icon href=data:,><main>Inventory</main>"
            if not row:
                html += (
                    '<form action="/new" method="post"><input name="v"><button>Add</button></form>'
                )
            else:
                html += f"<ul><li>{row[0]}</li></ul>"
                html += (
                    '<form action="/item/3" method="post"><input name="v">'
                    "<button>Change</button></form>"
                )
                html += '<form action="/remove/3" method="post"><button>Remove</button></form>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(html.encode())

        def do_POST(self):
            body = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
            calls.append(self.path)
            with closing(sqlite3.connect(copy.work)) as db:
                if self.path == "/new":
                    db.execute("INSERT INTO items VALUES(3,?)", (body[b"v"][0].decode(),))
                elif self.path == "/item/3":
                    value = "wrong" if fault == "wrong_value" else body[b"v"][0].decode()
                    db.execute("UPDATE items SET caption=? WHERE pk=3", (value,))
                elif self.path == "/remove/3":
                    db.execute("DELETE FROM items WHERE pk=3")
                db.commit()
            self.send_response(303)
            self.send_header("Location", "/all")
            self.end_headers()

    async def choose(turn):
        if turn["phase"] == "check":
            if fault == "lost_agent":
                raise cli.Missing("agent_disconnected")
            return dict(op="check")
        phase = turn["phase"]
        if phase != "delete" and turn["turn"] in (1, 4):
            return dict(op="fill", id=1, sample="Winter" if phase == "create" else "Summer")
        return dict(op="click", id=3 if phase == "delete" else 2, effect=phase)

    monkeypatch.setattr(cli, "receive", choose)
    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        scope = plan(fixture=key, port=server.server_port)
        path = tmp_path / "plan.json"
        path.write_text(scope.model_dump_json())

        def invoke(out, **extra):
            cli.exercise(path, out, **extra)
            digest = json.loads(capsys.readouterr().out)["approval"]
            try:
                cli.exercise(path, out, approve=digest, **extra)
            except typer.Exit:
                pass
            result = json.loads(capsys.readouterr().out)
            assert copy.matches() and not copy.pending.exists()
            row = cli.verified(scope, out, result["receipt"])
            assert row["restoration"] == "RESTORED"
            assert row["gate"] == result["gate"]
            return result

        try:
            out = tmp_path / "first"
            result = invoke(out)
            if fault == "normal":
                assert result["gate"] == "PASS"
                second = invoke(tmp_path / "again", previous=out, sha=result["receipt"])
                assert second["gate"] == "PASS" and second["parent"] == result["receipt"]
                assert calls == ["/new", "/item/3", "/remove/3"] * 2
                receipt = out / "receipt.json"
                receipt.write_bytes(receipt.read_bytes() + b" ")
                with pytest.raises(ValueError):
                    cli.verified(scope, out, result["receipt"])
            elif fault == "wrong_value":
                assert result["gate"] == "BLOCK" and result["stop"] == "storage_mismatch"
                assert calls == ["/new", "/item/3"]
            else:
                assert result["gate"] == "INCONCLUSIVE" and result["stop"] == "agent_disconnected"
                assert calls == ["/new"]
            assert hashlib.sha256(src.read_bytes()).hexdigest() == copy.manifest["scope"]["seed"]
        finally:
            server.shutdown()
