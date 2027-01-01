"""A private HTTPS fixture with real native posts, independent state and fault injection."""

import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import pytest
import typer
from testos_cli import web_flow as cli
from testos_contracts.web_flow import Flow
from testos_gui.web_flow import Scope
from testos_kernel.web_exercise import Stop
from testos_kernel.web_flow import Item, identify, verdict


def plan(**changes):
    fixture = dict(
        format="web-flow/1",
        origin="https://fixture.example",
        isolated_recoverable=True,
        listing="/list",
        ready="#ready",
        rows="article",
        create="/add",
        search="/list?q={sample}",
        update="/change/{id}",
        delete="/remove/{id}",
        cleanup_if_interrupted=True,
        fields=["title", "date", "size", "family", "species", "notes", "line", "flag"],
        captions=[
            "Add",
            "Edit",
            "Remove",
            "Confirm",
            "Save",
            "Title",
            "Date",
            "Size",
            "Family",
            "Species",
            "Dog",
            "Notes",
            "Append",
            "Drop row",
            "Line",
            "Flag",
        ],
        samples=["Synthetic comment"],
        cookie="trial",
        settle_ms=100,
    )
    return Flow.model_validate({**fixture, **changes})


@pytest.mark.parametrize(
    "bad",
    [
        {"public_local_labels": True},
        {"isolated_recoverable": False},
        {"origin": "http://host"},
        {"delete": "/change/{id}"},
        {"reads": ["/remove/42"]},
        {"hidden": ["size"]},
        {"assets": "/"},
        {"update": "/change/{id}.json"},
        {"search": "/other?x={sample}"},
    ],
)
def test_perimeter(bad):
    with pytest.raises(ValueError):
        plan(**bad)


def test_owned_identity_and_neighbors():
    old = {"17": "original"}
    first = Item("17", "original", False)
    new = Item("21", "sample", True)
    assert identify(old, [first, new], "sample", None) == "21"
    for rows in (
        [new],
        [new, new],
        [Item("17", "sample", True)],
        [first, Item("22", "sample", True)],
        [first, new, Item("23", "sample", True)],
    ):
        with pytest.raises(Stop):
            identify(old, rows, "sample", "21")


def test_post_requires_exact_agreement_even_when_armed():
    net = Scope(plan(), "127.0.0.1", 10)
    net.armed = ("create", "/add")
    net.body = [("title", "item"), ("line", "a"), ("line", "b")]
    req = {
        "method": "POST",
        "url": net.origin + "/add",
        "headers": {"Content-Type": "application/x-www-form-urlencoded"},
    }
    payload = b"title=item&line=a&line=b"
    assert not net.permit(req, "XHR", payload)
    assert not net.permit(req, "Document", b"title=item&line=b&line=a")
    assert not net.permit(req, "Document", payload + b"&extra=1")
    assert net.permit(req, "Document", payload) == "create"
    assert not net.permit(req, "Document", payload)


@pytest.fixture
def backend(local_tls):
    state = {"mode": "", "posts": [], "reads": [], "fields": {}, "key": 1}

    class App(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, text="", code=200):
            if self.headers.get("Cookie") != "trial=demo-cookie":
                text, code = "", 403
            self.send_response(code)
            if code == 303:
                self.send_header("Location", "/list")
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(text.encode())))
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            parts = urlsplit(self.path)
            state["reads"].append(parts.path)
            data = state["fields"]
            title = data.get("title", "")
            key = state["key"]
            if parts.path == "/list":
                text = "<main id=ready><a href='/add'>Add</a>"
                query = parse_qs(parts.query).get("q", [""])[0]
                if not query:
                    text += "<article><a href='/change/1'>Private neighbor</a></article>"
                if title and query in title:
                    suffix = "?from=filter" if query else ""
                    text += (
                        f"<article><span>{title}</span>"
                        f"<a href='/change/{key}{suffix}'>Edit</a>"
                        f"<a href='/remove/{key}'>Remove</a></article>"
                    )
                    if state["mode"] == "duplicate":
                        text += f"<article><a href='/change/other'>{title}</a></article>"
                return self.reply(text + "</main>")
            if parts.path == f"/remove/{key}":
                if state["mode"] == "similar":
                    title += "Extra"
                return self.reply(
                    f"<form method=post><strong>{title}</strong><button>Confirm</button></form>"
                )
            if parts.path not in ("/add", f"/change/{key}"):
                return self.reply("", 404)
            checked = "checked" if data.get("flag") else ""
            selected = "selected" if data.get("family") == "m" else ""
            animal = "selected" if data.get("species") == "d" else ""
            line = "<input aria-label=Line name=line value='" + data.get("line", "") + "'>"
            page = (
                f"<form method=post><input name=title aria-label=Title value='{title}'>"
                f"<input type=date name=date aria-label=Date value='{data.get('date', '')}'>"
                "<input type=number name=size min=1 max=20 step=2 aria-label=Size "
                f"value='{data.get('size', '')}'>"
                "<select name=family aria-label=Family onchange='this.form.species.disabled=false'>"
                f"<option>Other</option><option value=m {selected}>Mammal</option></select>"
                f"<select name=species aria-label=Species {'' if selected else 'disabled'}>"
                f"<option>Other</option><option value=d {animal}>Dog</option></select>"
                f"<input name=flag type=checkbox aria-label=Flag {checked}>"
                f"<textarea aria-label=Notes name=notes>{data.get('notes', '')}</textarea>"
                "<button type=button onclick='this.after(this.form.querySelector("
                "&quot;template&quot;).content.cloneNode(true))'>Append</button>"
                f"<template><div role=row>{line}"
                "<button type=button onclick='this.parentNode.remove()'>Drop row</button>"
                f"</div></template>{line if title else ''}<button>Save</button></form>"
            )
            if state["mode"] == "rewrite":
                page += (
                    "<script>document.querySelector('textarea').oninput="
                    "e=>e.target.form.size.value=7</script>"
                )
            self.reply(page)

        def do_POST(self):
            body = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            state["posts"].append(self.path)
            if self.path.startswith("/remove/"):
                if state["mode"] != "sticky":
                    state["fields"] = {}
            else:
                if self.path == "/add":
                    state["key"] += 1
                state["fields"] = {k: v[0] for k, v in body.items()}
                if state["mode"] == "wrong":
                    state["fields"]["size"] = "9"
            self.reply("", 303)

    with local_tls(App):
        yield state


@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="needs Chromium")
@pytest.mark.parametrize(
    "fault,expected,cleanup,posts",
    [
        ("", "PASS", "ABSENCE_VERIFIED", 3),
        ("wrong", "BLOCK", "REQUIRED", 1),
        ("shutdown", "BLOCK", "REQUIRED", 1),
        ("duplicate", "INCONCLUSIVE", "REQUIRED", 1),
        ("interrupt", "INCONCLUSIVE", "ABSENCE_VERIFIED", 2),
        ("without_cleanup", "INCONCLUSIVE", "REQUIRED", 1),
        ("sticky", "BLOCK", "REQUIRED", 3),
        ("similar", "INCONCLUSIVE", "REQUIRED", 2),
        ("rewrite", "INCONCLUSIVE", "NOT_NEEDED", 0),
        ("model", "PASS", "ABSENCE_VERIFIED", 3),
        ("budget", "INCONCLUSIVE", "ABSENCE_VERIFIED", 2),
    ],
)
def test_browser_only(tmp_path, backend, monkeypatch, fault, expected, cleanup, posts):
    backend["mode"] = fault
    if fault == "shutdown":
        backend["mode"] = "wrong"
        run_driver = cli.driver.run

        async def fail_on_exit(*args):
            try:
                await run_driver(*args)
            except Stop as failure:
                assert str(failure) == "field_mismatch"
                raise RuntimeError("simulated teardown failure") from failure

        monkeypatch.setattr(cli.driver, "run", fail_on_exit)
    scope = plan(cleanup_if_interrupted=fault != "without_cleanup")
    path = tmp_path / "scope.json"
    path.write_text(scope.model_dump_json())
    steps = iter(
        [
            ("Add", {}),
            ("Title", dict(op="fill", sample="Alpha")),
            ("Date", dict(op="input", value="2027-05-10")),
            ("Size", dict(op="input", value="5")),
            ("Family", dict(op="pick", option=2)),
            ("Species", dict(op="pick", option=2)),
            ("Flag", {}),
            ("Notes", dict(op="input", example=1)),
            ("Append", {}),
            *([("Drop row", {}), ("Append", {})] if not fault else []),
            ("Line", dict(op="input", example=1)),
            ("Save", dict(effect="create")),
            ("", dict(op="check")),
            ("Edit", {}),
            ("Title", dict(op="fill", sample="Beta")),
            ("Size", dict(op="input", value="11")),
            ("Save", dict(effect="update")),
            ("", dict(op="check")),
            ("Remove", {}),
            ("Confirm", dict(effect="delete")),
            ("", dict(op="check")),
        ]
    )
    seen = []

    def action(turn):
        seen.append(turn)
        if fault in ("interrupt", "without_cleanup") and turn["phase"] == "check":
            raise EOFError
        label, params = next(steps)
        if not label:
            return params
        (control,) = [x for x in turn["controls"] if x["label"] == label]
        return {"op": "click", "id": control["id"], **params}

    async def choose(turn):
        return action(turn)

    def fake_model(model, instruction, data):
        assert model["model"] == "demo" and instruction == cli.PROMPT
        assert data["turn"] == len(data["history"]) + 1
        assert all(x not in json.dumps(data) for x in ("fixture.example", "/change/", "/remove/"))
        return action(data)

    opts = {}
    if fault in ("model", "budget"):
        opts = dict(model_goal="Exercise one sample", model_calls=20 if fault == "model" else 11)
        monkeypatch.setattr(cli.browser_directed, "ask", fake_model)
        monkeypatch.setenv("TESTOS_VISION_MODEL", "demo")
        monkeypatch.setenv("TESTOS_VISION_URL", "https://model.example/")
    output = []
    monkeypatch.setattr(cli, "receive", choose)
    monkeypatch.setattr(cli, "echo", output.append)

    def run(folder, previous=None, sha=""):
        cli.flow(path, folder, previous=previous, sha=sha, **opts)
        monkeypatch.setenv("TESTOS_FLOW_COOKIE", "demo-cookie")
        try:
            cli.flow(path, folder, output[-1]["approval"], previous, sha, **opts)
        except typer.Exit as exc:
            assert exc.exit_code in (1, 3)
        data = (folder / "receipt.json").read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        assert output[-1]["receipt"] == digest
        assert b"demo-cookie" not in data and b"Private neighbor" not in data
        return cli.verified(scope, folder, digest), digest

    first = tmp_path / "first"
    record, sha = run(first)
    assert (record["gate"], record["cleanup"], len(backend["posts"])) == (
        expected,
        cleanup,
        posts,
    ), output[-1]
    assert all(
        "Private neighbor" not in json.dumps(t)
        and "demo-cookie" not in json.dumps(t)
        and "TestOS" not in json.dumps(t)
        for t in seen
    )
    if not fault:
        assert backend["posts"] == ["/add", "/change/2", "/remove/2"]
        assert backend["fields"] == {}
        assert len(seen) == 22 and all(c["search"] for c in record["checks"])
        assert [any(c["label"] == "Line" for c in t["controls"]) for t in seen[8:12]] == [
            False,
            True,
            False,
            True,
        ]
        assert record["checks"][0]["fields"] == 8
        assert verdict(dict(record, observer_errors=1)) == "INCONCLUSIVE"
        with pytest.raises(ValueError):
            cli.verified(scope, first, "0" * 64)
        replay, _ = run(tmp_path / "replay", first, sha)
        assert replay["gate"] == "PASS", output[-1]
        assert replay["parent"] == sha and len(seen) == 22
        assert backend["posts"][-3:] == ["/add", "/change/3", "/remove/3"]
    if fault == "rewrite":
        assert record["stop"] == "selected_value_changed"
    if fault in ("shutdown", "wrong"):
        assert record["stop"] == "field_mismatch"
        if fault == "shutdown":
            assert record["secondary_stop"] == "browser_incomplete"
    if opts:
        assert record["model_calls"] == opts["model_calls"] == len(seen)
        if fault == "budget":
            assert record["stop"] == "model_budget"
    if fault == "duplicate":
        assert record["stop"] == "record_not_unique"
    if fault == "interrupt":
        assert backend["posts"] == ["/add", "/remove/2"] and not backend["fields"]
    if fault == "sticky":
        assert record["stop"] == "delete_not_reflected"
    if fault == "similar":
        assert record["stop"] == "delete_not_confirmed"
