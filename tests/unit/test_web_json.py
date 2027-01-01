"""Exercise actual Fetch and XHR against an isolated TLS service, including rejected requests."""

import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import typer
from testos_cli import web_flow as cli
from testos_contracts.web_flow import Flow
from testos_gui.web_flow import Scope
from testos_kernel.web_exercise import Stop
from testos_kernel.web_flow import Item, MarkedCollection
from testos_kernel.web_json import matches


def config(method="PATCH"):
    return dict(
        format="web-flow/2",
        origin="https://fixture.example",
        isolated_recoverable=True,
        listing="/calendar",
        create="/calendar",
        update="/calendar",
        delete="/calendar",
        search="/calendar?q={sample}",
        ready="#grid.ready",
        rows="article",
        fields=["label", "start", "details.seats", "enabled"],
        settle_ms=120,
        reads=["/api/slots"],
        cleanup_if_interrupted=True,
        captions=[
            "Add slot",
            "Label",
            "Start",
            "Seats",
            "Enabled",
            "Save",
            "Edit",
            "Remove",
            "Confirm removal",
        ],
        api=dict(
            collection="/api/slots",
            item="/api/slots/{id}",
            marker="label",
            method=method,
            editor="#editor",
            detail_read=True,
            search_read="/api/slots?q={sample}",
            response_key="id",
            dialog=dict(
                row_key="data-key",
                edit=".edit",
                remove=".remove",
                confirm="#confirm",
                commit="#yes",
            ),
        ),
    )


def handler(state):
    class Service(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, code, body=b"", content="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", content)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            route = urlsplit(self.path)
            if state["mode"] == "signin":
                if route.path == "/signin":
                    return self.respond(
                        200,
                        b'<form method=post action="/auth"><input name=u>'
                        b"<input name=p type=password><button>Go</button></form>",
                        "text/html",
                    )
                if self.headers.get("Cookie") != "trial=isolated":
                    return self.respond(403)
                if route.path == "/home":
                    return self.respond(200, b"<nav>Welcome</nav>", "text/html")
            if route.path == "/calendar":
                html = Path(__file__).with_name("web_json.html").read_text()
                return self.respond(
                    200, html.replace("@mode@", state["mode"]).encode(), "text/html"
                )
            if route.path == "/api/slots":
                q = parse_qs(route.query).get("q", [""])[0]
                data = [r for r in state["items"] if q in r["label"]]
                if state.get("assigned"):
                    if state["mode"] == "query-wrong" and q and data:
                        data = [dict(data[0], start="2027-03-05")]
                    return self.respond(
                        200,
                        json.dumps(
                            dict(
                                accepted=True,
                                results=data,
                                total=len(data) + int(bool(q) and state["mode"] == "partial"),
                            )
                        ).encode(),
                    )
                return self.respond(200, json.dumps(data).encode())
            for row in state["items"]:
                if route.path == "/api/slots/" + str(row["id"]):
                    return self.respond(200, json.dumps(row).encode())
            self.respond(404)

        def write_item(self):
            if state["mode"] == "signin":
                if self.path == "/auth":
                    self.rfile.read(int(self.headers["Content-Length"]))
                    self.send_response(303)
                    self.send_header("Location", "/home")
                    self.send_header("Set-Cookie", "trial=isolated; Secure; HttpOnly; Path=/")
                    self.end_headers()
                    return
                if self.headers.get("Cookie") != "trial=isolated":
                    return self.respond(403)
            state["writes"].append((self.command, self.path))
            if self.command == "DELETE":
                assert self.path == "/api/slots/" + str(state["items"][-1]["id"])
                state["items"].pop()
                if state.get("assigned"):
                    return self.respond(200, b'{"accepted":true}')
                return self.respond(204)
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.command == "POST":
                state["last"] += 1
                if state.get("assigned"):
                    if state["mode"] == "rejected":
                        return self.respond(200, b'{"accepted":false}')
                    state["items"].append(dict(data, id=data["label"]))
                    return self.respond(201, b'{"accepted":true}')
                state["items"].append(dict(data, id=state["last"]))
                if state["mode"] == "corrupt":
                    state["items"][-1]["details"]["seats"] += 2
                result = 1 if state["mode"] == "bad_key" else state["last"]
                return self.respond(201, json.dumps(dict(id=result)).encode())
            state["items"][-1].update(data)
            if state.get("assigned"):
                return self.respond(200, b'{"accepted":true}')
            self.respond(204)

        do_POST = do_PUT = do_PATCH = do_DELETE = write_item

    return Service


def initial(mode=""):
    return dict(last=1, items=[dict(id=1, label="Existing")], mode=mode, writes=[])


@pytest.mark.parametrize(
    "payload",
    [
        b'{"a":1,"a":1}',
        b'{"a":true}',
        b'{"a":1,"b":0}',
        b'{"a":"1"}',
        b'{"a":NaN}',
        b'{"a":1.0000000000000000001}',
        b'{"a":1,"x":[]}',
        b'{"a.b":1}',
        b'{"a":null}',
    ],
)
def test_closed_projection(payload):
    assert not matches(payload, {"a": ("number", "1")})
    assert matches(b'{"rows":[{"value":2}]}', {"rows[0].value": ("number", "2")})


def test_json_boundary():
    data = config()
    plan = Flow.model_validate(data)
    scope = Scope(plan, "127.0.0.1", 20)
    req = dict(url=plan.origin + "/api/slots/12", headers={}, method="DELETE")
    assert not scope.permit(req, "Fetch", b"")
    scope.armed = ("delete", "/api/slots/12")
    scope.api.key = "12"
    assert not scope.permit(req, "Document", b"")
    assert not scope.permit(req, "Fetch", b"{}")
    assert not scope.permit(dict(req, method="PATCH"), "XHR", b"")
    assert not scope.permit(dict(req, headers={"X-HTTP-Method-Override": "PUT"}), "XHR", b"")
    assert scope.permit(req, "Fetch", b"") == "delete"
    assert not scope.permit(req, "Fetch", b"")
    with pytest.raises(ValueError):
        Flow.model_validate(dict(data, format="web-flow/1"))
    with pytest.raises(ValueError):
        Flow.model_validate(dict(data, api=dict(data["api"], item="/api/slots")))


def test_keyed_collection_preserves_duplicate_neighbors():
    old = Item("A", "A, unchanged", False)
    own = Item("X", "X, new", True)
    check = MarkedCollection([old, old], "X")
    check.verify([old, own, old], present=True)
    check.verify([old, old], present=False)
    for rows in [
        [own, old],
        [old, old, own, own],
        [old, old, Item("Y", "X", True)],
        [old, own, Item("A", "A, changed", False)],
    ]:
        with pytest.raises(Stop):
            check.verify(rows, present=True)
    with pytest.raises(Stop):
        check.verify([old, own, old], present=False)
    with pytest.raises(Stop):
        MarkedCollection([own], "X")
    assert matches('{"数量":2}'.encode(), {"数量": ("number", "2")})
    assert not matches('{"数量":2,"其他":1}'.encode(), {"数量": ("number", "2")})


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="needs Chromium")
@pytest.mark.parametrize(
    "mode,gate,posts",
    [
        ("", "PASS", 3),
        ("put", "PASS", 3),
        ("signin", "PASS", 3),
        ("assigned", "PASS", 3),
        ("partial", "INCONCLUSIVE", 1),
        ("query-wrong", "BLOCK", 1),
        ("render-wrong", "BLOCK", 1),
        ("rejected", "INCONCLUSIVE", 1),
        ("locked-wrong", "INCONCLUSIVE", 1),
        ("extra", "INCONCLUSIVE", 0),
        ("wrong_id", "INCONCLUSIVE", 1),
        ("corrupt", "BLOCK", 1),
        ("bad_key", "INCONCLUSIVE", 1),
        ("disconnect", "INCONCLUSIVE", 2),
        ("blank", "INCONCLUSIVE", 3),
    ],
)
def test_json_dialog(local_tls, tmp_path, monkeypatch, mode, gate, posts):
    state = initial(mode)
    plan = config("PUT" if mode == "put" else "PATCH")
    if mode in ("assigned", "rejected", "locked-wrong", "partial", "query-wrong", "render-wrong"):
        state["assigned"] = True
        state["items"].extend(
            dict(id=k + 2, label=f"Prior {k}" if k > 1 else "") for k in range(240)
        )
        plan["api"]["dialog"].pop("row_key")
        plan.pop("search")
        plan["api"]["query_form"] = dict(field="#filter", submit="#apply")
        plan["api"].update(
            client_key=dict(
                cell="span",
                acknowledgement="accepted",
                row_limit=300,
                collection_check=dict(
                    rows="results", count="total", columns=dict(label="span", start="strong")
                ),
            ),
            response_key="label",
        )
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan))
    output = []
    monkeypatch.setattr(cli, "echo", output.append)
    steps = iter(
        [
            ("Add slot", {}),
            ("Label", dict(op="fill", sample="Alpha")),
            ("Start", dict(op="input", value="2027-01-04")),
            ("Seats", dict(op="input", value="3")),
            ("Seats", dict(op="input", value="4")),
            ("Enabled", {}),
            ("Save", dict(effect="create")),
            ("", dict(op="check")),
            ("Edit", {}),
            *([] if state.get("assigned") else [("Label", dict(op="fill", sample="Beta"))]),
            ("Seats", dict(op="input", value="6")),
            ("Save", dict(effect="update")),
            ("", dict(op="check")),
            ("Remove", {}),
            ("Confirm removal", dict(effect="delete")),
            ("", dict(op="check")),
        ]
    )
    turns = []

    async def choose(turn):
        turns.append(turn)
        if turn["phase"] == "check" and mode == "disconnect":
            raise EOFError
        label, action = next(steps)
        if not label:
            return action
        opts = [
            o
            for o in turn["controls"]
            if o["label"] == label and (label not in ("Edit", "Remove") or o["nearRecord"])
        ]
        return {"op": "click", "id": opts[0]["id"], **action}

    monkeypatch.setattr(cli, "receive", choose)
    auth = None
    if mode == "signin":
        auth = tmp_path / "signin.json"
        auth.write_text(
            json.dumps(
                dict(
                    site=dict(
                        origin=plan["origin"],
                        views=[dict(path="/home")],
                        login=dict(mode="form", page="/signin", post="/auth", ready="nav"),
                    ),
                    compare=dict(
                        page=1,
                        table="table",
                        key="Ref",
                        field="Stage",
                        opener="button",
                        detail="aside",
                        detail_key="b",
                        detail_field="span",
                    ),
                )
            )
        )
        monkeypatch.setattr(cli, "secrets_for", lambda *_: ("tester", "sample-pass"))

    def run(folder, prior=None, sha=""):
        cli.flow(path, folder, previous=prior, sha=sha, sign_in=auth)
        try:
            cli.flow(path, folder, output[-1]["approval"], prior, sha, sign_in=auth)
        except typer.Exit:
            pass
        receipt = (folder / "receipt.json").read_bytes()
        digest = hashlib.sha256(receipt).hexdigest()
        assert b"Existing" not in receipt and b"TestOS" not in receipt
        if auth:
            assert b"sample-pass" not in receipt and b"trial=isolated" not in receipt
            assert json.loads(receipt).get("login") == "CONFIRMED", output[-1]
        return cli.verified(Flow.model_validate(plan), folder, digest), digest

    with local_tls(handler(state)):
        first = tmp_path / "first"
        row, sha = run(first)
        assert (row["gate"], len(state["writes"])) == (gate, posts), output[-1]
        assert turns[4]["feedback"] == "sample_rejected"
        assert state["items"][0] == dict(id=1, label="Existing")
        if gate == "PASS":
            assert all(c["search_read"] for c in row["checks"])
            assert row["checks"][0]["detail_matched"]
            assert len(state["items"]) == (241 if state.get("assigned") else 1)
            if mode == "assigned":
                assert [c["rows"] for c in row["checks"]] == [242, 242, 241]
                assert all(c["query_verified"] and c["list_verified"] for c in row["checks"])
                from testos_kernel.web_flow import verdict

                incomplete = dict(row["checks"][0])
                incomplete.pop("query_verified")
                assert verdict(dict(row, checks=[incomplete, *row["checks"][1:]])) == "INCONCLUSIVE"
                assert all(
                    o["nearRecord"]
                    for t in turns
                    for o in t["controls"]
                    if o["label"] in ["Edit", "Remove"]
                )
                replay, _ = run(tmp_path / "repeat", first, sha)
                assert replay["gate"] == "PASS", output[-1]
            if not mode:
                replay, _ = run(tmp_path / "second", first, sha)
                assert replay["gate"] == "PASS", output[-1]
                assert replay["parent"] == sha and len(turns) == 16
                assert state["writes"][-1] == ("DELETE", "/api/slots/3")
        if mode == "disconnect":
            assert row["cleanup"] == "ABSENCE_VERIFIED"
            assert state["writes"][-1] == ("DELETE", "/api/slots/2")
        if mode in ("query-wrong", "render-wrong"):
            check = row["checks"][0]
            assert check["reopened"] and check["detail_matched"]
            assert check["query_verified"] is False
            assert check["list_verified"] is (mode == "query-wrong")
        if mode == "blank":
            assert row["cleanup"] == "REQUIRED" and row["stop"] == "listing_unavailable"
