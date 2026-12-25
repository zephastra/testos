"""Exercise a native form, a WSGI insert, ASGI edit and read-only role policy."""

import asyncio
import importlib.util
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from testos_cli.form_check import check, read_result
from testos_cli.local_fixture import Fixture, create
from testos_contracts.form import FormPlan

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium"
)
SOURCE = Path(__file__).resolve().parents[2] / "testing/form_example"
PLAN = json.loads((SOURCE / "plan.json").read_text())
APP = (SOURCE / "app.py").read_text(encoding="utf8")

ASGI = """
import sqlite3
from contextlib import closing
from testos_cli.form_adapter import serve

def factory(path,role):
    assert role=="designer"
    async def app(scope,receive,send):
        with closing(sqlite3.connect(path)) as db:
            status,mime=200,b"text/html"
            size=db.execute("SELECT SUM(size) FROM panels").fetchone()[0]
            if scope["path"]=="/dimensions":
                body=f'''<output data-testid="width">{size}</output>
                <form id="edit" method="POST" action="/resize">
                <select name="size"><option>2</option><option>8</option></select>
                <input type="submit"></form>'''.encode()
            elif scope["path"]=="/read":
                mime=b"application/json"
                body=('{\"width\":'+str(size)+'}').encode()
            else:
                assert scope["method"]=="POST"
                assert (await receive())["body"]==b"size=8"
                db.execute("UPDATE panels SET size=8 WHERE slot=1")
                db.commit()
                status,body=204,b""
            await send(dict(type="http.response.start",status=status,
                            headers=[(b"content-type",mime)]))
            await send(dict(type="http.response.body",body=body))
    return app
serve(factory,asgi=True)
"""

REJECT = """
import sqlite3
from contextlib import closing
from testos_cli.form_adapter import serve
def factory(path,role):
    def app(env,start):
        with closing(sqlite3.connect(path)) as db:
            count=db.execute("SELECT count(*) FROM bookings").fetchone()[0]
            if env["REQUEST_METHOD"]=="POST":
                assert role=="viewer" and env["wsgi.input"].read()==b"seats=5"
                start("409 Conflict",[])
                return [b"unavailable"]
            if env["PATH_INFO"]=="/counts":
                start("200 OK",[("Content-Type","application/json")])
                return [('{\"active\":'+str(count)+'}').encode()]
            start("200 OK",[("Content-Type","text/html")])
            return [f'''<output data-testid="count">{count}</output>
                <form id="reserve" action="/reservations" method="post">
                <input type="number" name="seats"><button type="submit">Book</button>
                </form>'''.encode()]
    return app
serve(factory)
"""


def setup(tmp_path, monkeypatch, sql):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "results"))
    source = tmp_path / "seed.db"
    with closing(sqlite3.connect(source)) as db:
        db.executescript(sql)
    key = create(tmp_path, source, create(tmp_path, source, "")["digest"])["fixture"]
    return key, tmp_path / "harness.py"


def execute(root, spec, adapter, key, previous=None):
    args = () if not previous else (previous["id"], previous["sha"])
    plan = FormPlan.model_validate(spec)
    p = check(root, plan, adapter, key, "", *args)
    result = check(root, plan, adapter, key, p["approve"], *args)
    assert Fixture(root, key).matches()
    assert read_result(root, result["id"], result["sha"])["result"] == result["result"]
    return result


def test_wrong_key_then_fixed_with_unmodified_oracle(tmp_path, monkeypatch):
    key, adapter = setup(
        tmp_path,
        monkeypatch,
        "CREATE TABLE samples(id INTEGER PRIMARY KEY,score INTEGER);"
        "INSERT INTO samples VALUES(1,2),(2,3);",
    )
    adapter.write_text(APP.replace('FAULT = "none"', 'FAULT = "swap"'), encoding="utf8")
    bad = execute(tmp_path, PLAN, adapter, key)
    assert bad["result"]["gate"] == "BLOCK" and bad["evidence"]["recovery"] == "RESTORED"
    assert bad["result"]["checks"]["after.total"] == "PASS"
    assert bad["result"]["checks"]["after.keyed_sha"] == "BLOCK"
    assert "TestOSSample" not in json.dumps(bad)
    adapter.write_text(APP, encoding="utf8")
    changed = dict(PLAN, after=4)
    with pytest.raises(ValueError):
        execute(tmp_path, changed, adapter, key, bad)
    good = execute(tmp_path, PLAN, adapter, key, bad)
    assert good["result"]["gate"] == "PASS"
    assert good["scope"] == bad["scope"] and good["adapter_sha"] != bad["adapter_sha"]
    from testos_cli.mcp_server import create_server

    server = None
    if importlib.util.find_spec("mcp"):
        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        server = create_server(
            project=tmp_path, local_only=True, measurement=f"form:{good['id']}:{good['sha']}"
        )
        assert [t.name for t in asyncio.run(server.list_tools())] == ["get_form_result"]
        _, report = asyncio.run(server.call_tool("get_form_result", {}))
        assert report["gate"] == "PASS" and report["retest"] and report["release"] == "UNDECIDED"
        assert not any(x in str(report) for x in ("editor", "samples", "score", str(tmp_path)))
    (Path(bad["folder"]) / "report.json").write_text("{}")
    if server:
        _, report = asyncio.run(server.call_tool("get_form_result", {}))
        assert report["gate"] == "INCONCLUSIVE"
    with pytest.raises(ValueError):
        read_result(tmp_path, good["id"], good["sha"])


@pytest.mark.parametrize(
    ("mode", "dynamic"), [("update", False), ("reject", False), ("update", True), ("reject", True)]
)
def test_other_apps(tmp_path, monkeypatch, mode, dynamic):
    if mode == "update":
        spec = dict(
            source="width_v1",
            role="designer",
            page="/dimensions",
            submit="/resize",
            readback="/read",
            form_id="edit",
            output_id="width",
            fields={"size": 8},
            table="panels",
            key="slot",
            column="size",
            metric="total",
            api_field=["width"],
            operation=mode,
            record=1,
            before=2,
            after=8,
            expected_status=204,
        )
        sql = "CREATE TABLE panels(slot INTEGER,size INTEGER); INSERT INTO panels VALUES(1,2);"
    else:
        spec = dict(
            source="seat_policy",
            role="viewer",
            page="/booking",
            submit="/reservations",
            readback="/counts",
            form_id="reserve",
            output_id="count",
            fields={"seats": 5},
            table="bookings",
            key="id",
            column="seats",
            metric="rows",
            api_field=["active"],
            operation=mode,
            record=2,
            before=None,
            after=None,
            expected_status=409,
        )
        sql = "CREATE TABLE bookings(id INTEGER,seats INTEGER); INSERT INTO bookings VALUES(1,3);"
    key, adapter = setup(tmp_path, monkeypatch, sql)
    app = ASGI if mode == "update" else REJECT
    if dynamic:
        app = app.replace("</form>", '</form><script src="/_testos/client.js"></script>')
        app = app.replace('b"size=8"', """b'{"size":8}'""").replace(
            'b"seats=5"', """b'{"seats":5}'"""
        )
        script = tmp_path / "client.js"
        script.write_text("""
        const form = document.querySelector("form");
        form.onsubmit = event => {
          event.preventDefault();
          const [[name, value]] = new FormData(form);
          fetch(form.action, { method: "POST", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({[name]: Number(value)}) });
        };
        """)
        adapter.write_text(app, encoding="utf8")
        params = (tmp_path, FormPlan.model_validate(spec), adapter, key)
        ticket = check(*params, "", client_script=script)
        run = check(*params, ticket["approve"], client_script=script)
        assert run["result"]["request"] == "MATCH", run["evidence"]
        assert read_result(tmp_path, run["id"], run["sha"])["result"] == run["result"]
        assert Fixture(tmp_path, key).matches()
    else:
        adapter.write_text(app, encoding="utf8")
        run = execute(tmp_path, spec, adapter, key)
    assert run["result"]["gate"] == "PASS", run["evidence"]
    assert run["evidence"]["posts"] == 1
    if mode == "reject":
        assert run["evidence"]["unchanged_image"]
        if dynamic:
            return
        adapter.write_text(
            REJECT.replace(
                'start("409 Conflict",[])',
                'db.executescript("CREATE TABLE audit(x INTEGER);")\n'
                '                start("409 Conflict",[])',
            ),
            encoding="utf8",
        )
        dirty = execute(tmp_path, spec, adapter, key)
        assert dirty["result"]["gate"] == "BLOCK"
        assert dirty["result"]["checks"]["after.keyed_sha"] == "PASS"
        assert dirty["result"]["checks"]["unchanged_image"] == "BLOCK"
        assert dirty["evidence"]["recovery"] == "RESTORED"
    assert run["evidence"]["recovery"] == ("RESTORED" if mode == "update" else "UNCHANGED")


CLIENT = (SOURCE / "client.js").read_text(encoding="utf8")
HARNESS = (SOURCE / "client_app.py").read_text(encoding="utf8")
SEED = (
    "CREATE TABLE samples(id INTEGER PRIMARY KEY, score INTEGER);"
    "INSERT INTO samples VALUES(1,2),(2,3);"
)


def test_json_client_detects_bad_request_and_rechecks_fixed_client(tmp_path, monkeypatch):
    key, adapter = setup(tmp_path, monkeypatch, SEED)
    adapter.write_text(HARNESS, encoding="utf8")
    script = tmp_path / "form.js"
    args = (tmp_path, FormPlan.model_validate(PLAN), adapter, key)
    script.write_text(CLIENT.replace("{ score, note }", "{ score: score + 1, note }"))
    initial = check(*args, "", client_script=script)
    bad = check(*args, initial["approve"], client_script=script)
    assert bad["result"]["gate"] == "BLOCK", bad["evidence"]
    assert bad["result"]["business"] == "NOT_RUN"
    assert bad["evidence"]["request"] == "MISMATCH" and "posts" not in bad["evidence"]
    assert bad["evidence"]["recovery"] == "UNCHANGED"
    script.write_text(CLIENT)
    parent = (bad["id"], bad["sha"])
    approval = check(*args, "", *parent, client_script=script)
    good = check(*args, approval["approve"], *parent, client_script=script)
    assert good["result"]["gate"] == "PASS", good["evidence"]
    assert good["evidence"]["recovery"] == "RESTORED"
    assert good["client_sha"] != bad["client_sha"] and good["scope"] == bad["scope"]
    assert good["adapter_sha"] == bad["adapter_sha"]
    assert "TestOSSample" not in json.dumps(good)
    assert read_result(tmp_path, good["id"], good["sha"])["original"]["id"] == bad["id"]
    assert Fixture(tmp_path, key).matches()
    if importlib.util.find_spec("mcp"):
        from testos_cli.mcp_server import create_server

        subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
        for row, status in ((bad, "MISMATCH"), (good, "MATCH")):
            server = create_server(
                project=tmp_path, local_only=True, measurement=f"form:{row['id']}:{row['sha']}"
            )
            _, evidence = asyncio.run(server.call_tool("get_form_result", {}))
            assert evidence["request"] == status and evidence["attempts"] == 1
            assert not any(
                x in str(evidence) for x in ("score", "note", "TestOSSample", str(tmp_path))
            )


@pytest.mark.parametrize(
    ("old", "new", "gate"),
    [
        ("  send();", "  send(); setTimeout(send, 40);", "BLOCK"),
        ("  send();", "  send(); send();", "BLOCK"),
        ("form.oninput = () => {", 'form.oninput = () => { fetch("/other");', "INCONCLUSIVE"),
        ("  send();", '  send(); fetch("/other");', "INCONCLUSIVE"),
        ('fetch("/samples"', 'fetch("/different"', "INCONCLUSIVE"),
        ('"application/json"', '"text/plain"', "INCONCLUSIVE"),
        ("{ score, note }", "{ score: String(score), note }", "BLOCK"),
        ("{ score, note }", "{ score, note, extra: 1 }", "BLOCK"),
        ("  send();", '  throw new Error("client failed");', "INCONCLUSIVE"),
    ],
)
def test_unapproved_json_is_never_dispatched(tmp_path, monkeypatch, old, new, gate):
    key, adapter = setup(tmp_path, monkeypatch, SEED)
    adapter.write_text(HARNESS, encoding="utf8")
    script = tmp_path / "form.js"
    assert old in CLIENT
    script.write_text(CLIENT.replace(old, new))
    args = (tmp_path, FormPlan.model_validate(PLAN), adapter, key)
    ticket = check(*args, "", client_script=script)
    report = check(*args, ticket["approve"], client_script=script)
    assert report["result"]["gate"] == gate, report["evidence"]
    if "setTimeout" in new:
        assert report["evidence"]["request"] == "REPEATED"
    assert report["result"]["business"] == "NOT_RUN" and "posts" not in report["evidence"]
    assert Fixture(tmp_path, key).matches() and report["evidence"]["recovery"] == "UNCHANGED"


def test_journey_rejects_scope_drift_and_preserves_original(tmp_path, monkeypatch):
    spec = json.loads((SOURCE / "journey.json").read_text())
    key, adapter = setup(
        tmp_path,
        monkeypatch,
        "CREATE TABLE samples(id INTEGER PRIMARY KEY,score INTEGER);"
        "INSERT INTO samples VALUES(1,2),(2,3);",
    )
    adapter.write_text(APP.replace('FAULT = "none"', 'FAULT = "old_view"'), encoding="utf8")
    p = check(tmp_path, FormPlan.model_validate(spec), adapter, key, "")
    changed = dict(spec, journey=dict(spec["journey"], result="/other"))
    with pytest.raises(ValueError, match="Approval changed"):
        check(tmp_path, FormPlan.model_validate(changed), adapter, key, p["approve"])
    bad = execute(tmp_path, spec, adapter, key)
    assert bad["format"] == "local-form/3"
    assert bad["result"]["checks"]["after.result_page"] == "BLOCK"
    assert bad["result"]["checks"]["after.ui"] == "PASS"
    assert bad["evidence"]["recovery"] == "RESTORED"
    adapter.write_text(APP, encoding="utf8")
    good = execute(tmp_path, spec, adapter, key, bad)
    assert good["original"]["id"] == bad["id"] and good["result"]["gate"] == "PASS"
    assert bad["scope"] == good["scope"]
    adapter.write_text(APP.replace('FAULT = "none"', 'FAULT = "wrong_link"'), encoding="utf8")
    blocked = execute(tmp_path, spec, adapter, key)
    assert "posts" not in blocked["evidence"]
    assert not blocked["result"]["ready"] and blocked["result"]["business"] == "NOT_RUN"
