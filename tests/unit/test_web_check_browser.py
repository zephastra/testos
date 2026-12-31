"""A real HTTPS origin on a disposable port. No customer or Internet connection."""

import asyncio
import json
import os
import socket
import ssl
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest
from testos_contracts.web_check import WebPlan
from testos_gui import web_boundary, web_check

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="needs local Chromium"
)


@pytest.fixture
def site(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    pytest.importorskip("playwright")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    host = "fixture.example"
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, host)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), False)
        .sign(key, hashes.SHA256())
    )
    pem, private = tmp_path / "cert", tmp_path / "key"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(pem, private)
    client = ssl.create_default_context(cafile=str(pem))
    state = {"requests": [], "record": "", "fault": ""}

    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, html="", code=200, **headers):
            data = html.encode()
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k.replace("_", "-"), v)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def logged(self):
            return self.headers.get("Cookie") == "trial=private-demo"

        def do_GET(self):
            state["requests"].append(self.path)
            if self.path == "/favicon.ico":
                self.reply("", 204)
                return
            if self.path == "/signin":
                self.reply(
                    '<form method=post action="/session"><input name=u>'
                    "<input name=p type=password><button>Go</button></form>"
                )
                return
            if self.path == "/":
                self.reply(
                    (
                        "<input name=changed>"
                        if state["fault"] == "changed"
                        else "<input type=search>"
                    )
                    + '<a href="/other">Link</a>'
                )
                return
            if self.path == "/filters":
                self.reply(
                    '<select onchange="document.querySelector('
                    + "'aside'"
                    + ').hidden=false"><option value=a>A</option>'
                    "<option value=b>B</option></select>"
                    "<aside hidden>Result</aside>"
                    '<input type=checkbox onchange="document.querySelector('
                    + "'main'"
                    + ').hidden=false"><main hidden>Changed</main>'
                    '<input type=text oninput="document.querySelector('
                    + "'article'"
                    + ').hidden=false"><article hidden>Edited</article>'
                )
                return
            if self.path == "/choices":
                self.reply(
                    '<input value="prefilled"><input autocomplete=username>'
                    "<form><input><input type=password></form>"
                    "<input type=checkbox checked><select><option>A</option>"
                    "<option selected>B</option></select>"
                    "<textarea></textarea><input disabled>"
                )
                return
            if not self.logged():
                self.reply("no", 403)
                return
            if state["fault"] == "expire" and self.path == "/details":
                self.reply("no", 401)
                return
            if state["fault"] == "redirect" and self.path == "/details":
                self.reply("", 302, Location="https://other.example/private")
                return
            page = "<nav>demo</nav>"
            if self.path == "/home":
                page += (
                    '<a href="/details">Details</a><a href="/unknown">More</a>'
                    "<span id=total>12</span>"
                )
                page += (
                    '<input type=search><button id=open onclick="document.querySelector('
                    + "'aside'"
                    + ').hidden=false">Show</button><aside hidden>Panel</aside>'
                )
                if state["fault"] == "extra":
                    page += '<script>fetch("/forbidden",{method:"POST",body:"x"});</script>'
            if self.path == "/details":
                page += (
                    "<span id=value>" + ("16" if state["fault"] == "wrong" else "12") + "</span>"
                )
                page += (
                    "<form action=/create method=post><input id=title name=title>"
                    "<button id=save>Save</button></form>"
                )
                if state["record"]:
                    page += (
                        f"<section><span>{state['record']}</span><form action=/remove method=post>"
                        f'<input type=hidden name=title value="{state["record"]}">'
                        "<button>Remove</button></form></section>"
                    )
            self.reply(page)

        def do_POST(self):
            state["requests"].append(self.path)
            values = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            if self.path == "/session" and values == {"u": ["test-role"], "p": ["fake-secret"]}:
                self.reply(
                    "",
                    303,
                    Location="/home",
                    Set_Cookie="trial=private-demo; Secure; HttpOnly; Path=/",
                )
            elif self.logged() and self.path in ("/create", "/remove"):
                if self.path == "/create":
                    state["record"] = values["title"][0]
                elif state["record"] == values["title"][0] and state["fault"] != "cleanup":
                    state["record"] = ""
                self.reply("", 303, Location="/details")
            else:
                self.reply("no", 403)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def connect(domain, ip):
        assert domain == host and ip == "127.0.0.1"
        sock = socket.create_connection((ip, server.server_port), timeout=4)
        return client.wrap_socket(sock, server_hostname=domain)

    monkeypatch.setattr(web_check, "resolve", lambda domain: "127.0.0.1")
    monkeypatch.setattr(web_boundary, "tls_socket", connect)
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def plan():
    return dict(
        origin="https://fixture.example",
        settle_ms=110,
        login=dict(mode="form", page="/signin", post="/session", ready="nav"),
        views=[dict(path="/home"), dict(path="/details", ready="#value")],
        checks=[dict(source=dict(page=1, field="#total"), other=dict(page=2, field="#value"))],
        interactions=[dict(page=1, action="click", target="#open", appears="aside")],
        trial=dict(
            disposable=True,
            recovery_confirmed=True,
            form=2,
            field="#title",
            submit="#save",
            create_post="/create",
            listing=2,
            rows="section",
            remove="button",
            remove_post="/remove",
            marker_key="title",
        ),
    )


def run(data):
    from testos_cli.local_verification import browser_pin

    path = browser_pin()[1]
    output = asyncio.run(
        web_check.execute(
            WebPlan.model_validate(data), path, ("test-role", "fake-secret"), lambda _: None, []
        )
    )
    assert not any(
        w in json.dumps(output)
        for w in ("private-demo", "fake-secret", "test-role", "/home", "/details", "#total")
    )
    return output


def test_real_form(site):
    result = run(plan())
    assert not result["stop"], (result, site)
    assert result["login"] == "CONFIRMED" and result["recovery"] == "ABSENCE_OBSERVED"
    assert not site["record"] and result["checks"] == result["interactions"] == [True]
    assert result["pages"][0]["links"] == [2]
    for endpoint in ("/create", "/session", "/remove"):
        assert site["requests"].count(endpoint) == 1
    assert "/unknown" not in site["requests"]


@pytest.mark.skipif(os.getenv("TESTOS_WEB_HEADED") != "1", reason="needs full Chromium UI")
def test_operator_login(site, monkeypatch):
    """Drive only the operator side of an isolated headed sign-in."""
    from testos_cli.web_check import engine
    from testos_kernel.web_review import evaluate

    data = plan()
    data.pop("trial")
    data["login"]["mode"] = "manual"
    data["reads"] = ["/favicon.ico"]
    data["seconds"] = 45
    scope = WebPlan.model_validate(data)
    executable = engine(True)[1]
    assert "headless" not in executable.lower()
    original = web_check.Visit.login

    async def sign_in(visit):
        for _ in range(200):
            if visit.net.armed:
                break
            await asyncio.sleep(0.1)
        await visit.page.locator("[name=u]").fill("test-role")
        await visit.page.locator("[name=p]").fill("fake-secret")
        await visit.page.locator("button").click()

    async def operator(visit, credentials):
        assert credentials is None
        await asyncio.gather(original(visit, credentials), sign_in(visit))

    monkeypatch.setattr(web_check.Visit, "login", operator)
    hints = []
    report = asyncio.run(web_check.execute(scope, executable, None, lambda _: None, hints))
    assert report["login"] == "CONFIRMED", json.dumps([report, hints, site["requests"]])
    assert evaluate(scope, report)["gate"] == "PASS"
    assert site["requests"].count("/session") == 1 and "/create" not in site["requests"]


@pytest.mark.parametrize("fault", ["expire", "redirect", "extra", "wrong", "cleanup"])
def test_stop_or_recover(site, fault):
    from testos_kernel.web_review import evaluate

    site["fault"] = fault
    result = run(plan())
    summary = evaluate(WebPlan.model_validate(plan()), result)
    assert summary["gate"] == "INCONCLUSIVE"
    assert "/forbidden" not in site["requests"]
    assert "/private" not in site["requests"]
    if fault == "cleanup":
        assert result["stop"] == "cleanup_unconfirmed" and result["recovery"] == "REQUIRED"
        assert site["record"] and site["requests"].count("/remove") == 1
        assert site["record"] not in json.dumps(result)
    else:
        assert "/create" not in site["requests"]
    if fault == "wrong":
        assert summary["failed"][0]["kind"] == "readback"


def invoke(*args, code=0):
    from testos_cli.main import app
    from typer.testing import CliRunner

    result = CliRunner().invoke(app, ["web-check", *map(str, args)])
    assert result.exit_code == code, (result.output, result.exception)
    if code != 2:
        return json.loads(result.stdout)


def test_readback_and_same_plan_retest(site, tmp_path, monkeypatch):
    cfg = plan()
    cfg.pop("trial")
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(cfg))
    before, after = tmp_path / "before", tmp_path / "after"
    site["fault"] = "wrong"
    cmd = ("run", path, before)
    pin = invoke(*cmd)["approval"]
    invoke(*cmd, "--approve", "wrong", code=2)
    assert not before.exists() and not site["requests"]

    def login():
        monkeypatch.setenv("TESTOS_UI_USER", "test-role")
        monkeypatch.setenv("TESTOS_UI_PASSWORD", "fake-secret")

    login()
    first = invoke(*cmd, "--approve", pin, code=1)
    assert first["summary"]["gate"] == "BLOCK"
    assert "/create" not in site["requests"]
    for file in before.iterdir():
        text = file.read_text(encoding="utf8")
        assert not any(w in text for w in ("fake-secret", "test-role", "private-demo", "/unknown"))
    site["fault"] = ""
    cmd = ("run", path, after, "--previous", before, "--sha", first["receipt"])
    pin = invoke(*cmd)["approval"]
    login()
    second = invoke(*cmd, "--approve", pin)
    assert second["summary"]["gate"] == "PASS"
    assert second["delta"]["previous_failures"] == first["summary"]["failed"]
    assert invoke("verify", path, after, second["receipt"])["parent"] == first["receipt"]
    focused = tmp_path / "focus.json"
    assert invoke("focus", path, after, second["receipt"], focused)["execution"] == "NOT_RUN"
    narrowed = WebPlan.model_validate_json(focused.read_bytes())
    assert len(narrowed.checks) == 1 and not narrowed.trial and not narrowed.interactions
    assert len(narrowed.views) == 2
    (after / "receipt.json").write_text("{}")
    invoke("verify", path, after, second["receipt"], code=2)


def test_map_agent_replay(site, tmp_path):
    path, folder = tmp_path / "plan.json", tmp_path / "map"
    invoke("init", "https://fixture.example", path)
    cmd = ("run", path, folder)
    result = invoke(*cmd, "--approve", invoke(*cmd)["approval"], code=3)
    assert result["summary"]["gate"] == "INCONCLUSIVE"
    out = tmp_path / "next.json"
    args = ("draft", path, folder, result["receipt"], out)
    opts = invoke(*args)
    assert opts["available"] == [dict(kind="search", page=1, control=1, required=False)]
    choices = tmp_path / "choices.json"
    choices.write_text('{"probes":[{"page":1,"control":2}]}')
    invoke(*args, "--choices", choices, code=2)
    choices.write_text('{"probes":[{"page":1,"control":1}]}')
    assert invoke(*args, "--choices", choices)["execution"] == "NOT_RUN"
    replay = ("run", out, tmp_path / "replay")
    final = invoke(*replay, "--approve", invoke(*replay)["approval"])
    assert final["summary"]["matched"] == 1
    assert "/other" not in site["requests"]
    site["fault"] = "changed"
    changed = (
        "run",
        out,
        tmp_path / "changed",
        "--previous",
        tmp_path / "replay",
        "--sha",
        final["receipt"],
    )
    halted = invoke(*changed, "--approve", invoke(*changed)["approval"], code=3)
    assert halted["stop"] == "page_changed" and halted["summary"]["unverified"] == 1


def test_filter_actions(site):
    data = dict(
        origin="https://fixture.example",
        views=[dict(path="/filters")],
        settle_ms=110,
        interactions=[
            dict(page=1, target="select", action="select", sample="b", appears="aside"),
            dict(page=1, target="[type=checkbox]", action="check", appears="main"),
            dict(page=1, target="[type=text]", action="fill", sample="TestOS", appears="article"),
        ],
    )
    result = run(data)
    assert result["interactions"] == [True, True, True] and not result["stop"]
    assert not result["posts"]


def test_filtered_probes(site):
    from testos_cli.web_check import candidates, proposal
    from testos_kernel.web_review import evaluate

    data = dict(origin="https://fixture.example", views=[dict(path="/choices")], settle_ms=110)
    base = WebPlan.model_validate(data)
    observation = run(data)
    assert "prefilled" not in json.dumps(observation)
    record = dict(observed=observation, summary=evaluate(base, observation))
    options = candidates(base, record)
    assert [c["kind"] for c in options] == ["checkbox", "select", "textarea"]
    draft = proposal(
        base, record, dict(probes=[dict(page=1, control=c["control"]) for c in options])
    )
    result = run(draft.model_dump())
    assert not result["stop"], result
    assert evaluate(draft, result)["matched"] == 3 and not result["posts"]


def test_explicit_path_suggestions(site):
    from testos_cli.local_verification import browser_pin

    hints = []
    data = WebPlan.model_validate(
        dict(origin="https://fixture.example", views=[dict(path="/signin")], settle_ms=110)
    )
    result = asyncio.run(web_check.execute(data, browser_pin()[1], None, lambda _: None, hints))
    assert "form /session" in hints
    assert "/session" not in site["requests"] and "/session" not in json.dumps(result)


def test_rejected_login_no_second_attempt(site):
    from testos_cli.local_verification import browser_pin

    cfg = WebPlan.model_validate(plan())
    result = asyncio.run(
        web_check.execute(cfg, browser_pin()[1], ("test-role", "incorrect"), lambda _: None, [])
    )
    assert result["login"] == "UNCONFIRMED"
    assert result["incidents"]["http_403"] == 1
    assert site["requests"].count("/session") == 1 and "/home" not in site["requests"]
    assert "/create" not in site["requests"]
