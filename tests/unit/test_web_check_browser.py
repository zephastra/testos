"""A real HTTPS origin on a disposable port. No customer or Internet connection."""

import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs

import pytest
from testos_contracts.web_check import WebPlan
from testos_gui import web_check

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="needs local Chromium"
)


@pytest.fixture
def site(local_tls, monkeypatch):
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
            if self.path in state.get("screens", {}):
                self.reply(state["screens"][self.path])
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

    monkeypatch.setattr(web_check, "resolve", lambda domain: "127.0.0.1")
    with local_tls(Site):
        yield state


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


def session_plan(site):
    scope = plan()
    for key in ("trial", "interactions", "checks"):
        scope.pop(key)
    scope["views"][1]["ready"] = "#toolbar"
    scope["reads"] = ["/overview", "/list?%E7%B1%BB%E5%9E%8B=&page=1"]
    site["screens"] = {
        "/home": """<nav>Welcome</nav><main style="height:1900px"></main><aside></aside>
        <script>addEventListener("scroll",async()=>{
          if(scrollY+innerHeight>=document.body.scrollHeight-5 && !window.done) {
            window.done=true;
            document.querySelector('aside').innerHTML=await (await fetch('/overview')).text()
          }
        })</script>""",
        "/overview": """<div style="cursor:pointer" onclick="location.href='/details'">
          <h3>Browse items</h3></div>""",
        "/details": """<nav>Back</nav><div id="toolbar" role="tablist">
          <button role="tab" onclick="document.querySelector('section').hidden=false">Items</button>
        </div><section hidden><input type=search minlength=7 maxlength=9>
        <select><option>A</option><option>B</option><option>C</option></select>
        <input type=checkbox><button id="query" onclick="load()">Query</button></section>
        <article></article><script>
        async function load(){
            if(document.querySelector("input").value||document.querySelector("select").selectedIndex||
               document.querySelector("[type=checkbox]").checked)throw Error();
            const text=await (await fetch('/list?%E7%B1%BB%E5%9E%8B=&page=1')).text();
            document.querySelector('article').innerHTML=text;
            document.querySelector('#open').onclick=async()=>{
                const response=await fetch('/item/Private-342');
                document.querySelector('footer').innerHTML=await response.text();
            }
        }</script><footer></footer>""",
        "/list?%E7%B1%BB%E5%9E%8B=&page=1": """<table><thead><tr><th>Ref</th><th>State</th>
            <th>Tools</th></tr></thead><tbody><tr><td>Private-342</td>
            <td><b>Pending</b></td><td><button id=open>View</button></td></tr>
            <tr><td>Private-355</td><td>Ready</td><td><button>View</button></td></tr>
            </tbody></table>""",
        "/item/Private-342": """<div role="dialog"><strong>Private-342</strong>
        <span>Pending</span></div>""",
    }
    return dict(
        site=scope,
        steps=[
            dict(page=1, title="Open collection", kind="click", text="Browse items", destination=2),
            dict(page=2, title="Items tab", kind="click", target="[role=tab]", appears="section"),
            dict(page=2, title="Search", kind="fill", target="[type=search]", after=[2]),
            dict(page=2, title="Filters", kind="select", target="select", after=[3]),
            dict(page=2, title="Include", kind="check", target="[type=checkbox]", after=[4]),
            dict(page=2, title="List", kind="click", target="#query", appears="table", after=[5]),
        ],
        compare=dict(
            page=2,
            table="table",
            key="Ref",
            field="State",
            part="b",
            opener="button",
            caption="View",
            detail="[role=dialog]",
            detail_key="strong",
            detail_field="span",
            detail_read="/item/{id}",
            after=[6],
        ),
    )


def direct_session(data, choices, *, interactive=False):
    from testos_cli.local_verification import browser_pin
    from testos_contracts.web_session import parse_plan
    from testos_gui import web_session
    from testos_kernel.web_session import evaluate

    turns = []

    async def decide(turn):
        turns.append(turn)
        choice = choices.pop(0)
        return choice if isinstance(choice, dict) else dict(choose=choice)

    scope = parse_plan(data)
    observed = asyncio.run(
        web_session.run(
            scope,
            browser_pin()[1],
            ("test-role", "fake-secret"),
            lambda _: None,
            decide,
            [],
            interactive=interactive,
        )
    )
    for word in (
        "Private",
        "Pending",
        "test-role",
        "fake-secret",
        "/item/",
        "Browse items",
        "private-demo",
    ):
        assert word not in json.dumps([observed, turns])
    return observed, evaluate(scope, observed), turns


def guided(site):
    data = session_plan(site)
    screens = site["screens"]
    screens["/home"] = screens["/home"].replace(
        "<nav>Welcome</nav>", "<header>Welcome</header><input hidden type=password>"
    )
    screens["/overview"] = '<a target=_blank href="/details">Browse items</a>'
    screens["/details"] = (
        """<header>Back</header><div id=toolbar>Actions</div>
       <table hidden><tr><th>State</th></tr></table><table style="display:none"></table>
       <article></article>"""
        + screens["/details"]
        .split("<article></article>")[1]
        .replace(
            """if(document.querySelector("input").value||document.querySelector("select").selectedIndex||
               document.querySelector("[type=checkbox]").checked)throw Error();""",
            "",
        )
        + "<script>load()</script>"
    )
    path = "/list?%E7%B1%BB%E5%9E%8B=&page=1"
    screens[path] = (
        screens[path]
        .replace("Ref</th>", "Ref <span>⇅</span></th>")
        .replace("State</th>", "State ▼</th>")
        .replace(
            "<button id=open>",
            "<button onclick=\"location.href='/bad'\">Transfer</button><button id=open>",
        )
    )
    data["site"]["login"]["ready"] = "header"
    data["site"]["reads"] = []
    data["guide"] = dict(
        landing_text="Browse items",
        links={"1": "Browse items"},
        labels=["Transfer", "View", "Progress"],
        wait_ms=6000,
        reads=[
            dict(page=1, paths=["/overview"]),
            dict(page=2, paths=["/list"], query="defaults", values=dict(page=["1"])),
        ],
    )
    data["steps"] = [dict(page=1, title="Collection", kind="navigate", destination=2)]
    data["compare"]["after"] = [1]
    return data, path


def label_goal(site):
    data = grid(site)
    data.pop("compare")
    data["intent"] = dict(
        page=2, via="Browse items", key="Ticket", field="Priority", caption="Inspect"
    )
    data["guide"] = dict(landing_text="Browse items", labels=["Progress", "Transfer", "Columns"])
    data["site"]["views"][1]["ready"] = "main"
    site["screens"] = {
        "/home": '<nav><a href="/details">Browse items</a></nav>',
        "/details": """<nav>Welcome</nav><main>
          <label>Priority</label><select><option>All</option></select><button>Columns</button>
          <table><tr><th>Ticket</th><th>Priority ↑</th><th>Actions</th></tr>
          <tr><td>Private-777</td><td>Pending</td><td>
          <button onclick="location.href='/bad'">Transfer</button>
          <button aria-haspopup="dialog" onclick="document.querySelector('dialog').showModal()">
            Inspect</button></td></tr></table>
          <dialog><dl><dt>Ticket</dt><dd>Private-777</dd>
          <dt>Priority</dt><dd>Pending</dd></dl></dialog>
        </main>""",
    }
    return data


@pytest.mark.parametrize(
    "case,gate",
    [
        ("exact", "PASS"),
        ("inline", "PASS"),
        ("different", "BLOCK"),
        ("filter", "INCONCLUSIVE"),
        ("other_record", "INCONCLUSIVE"),
        ("conflicting_action", "INCONCLUSIVE"),
        ("duplicate", "INCONCLUSIVE"),
        ("invalid_proposal", "INCONCLUSIVE"),
    ],
)
def test_label_goal_with_agent_proposed_inspection(site, case, gate):
    data = label_goal(site)
    page = site["screens"]["/details"]
    if case in ("inline", "filter"):
        page = page.replace("Priority ↑", "Progress")
    if case == "inline":
        page = page.replace(
            "<td>Pending</td>", "<td><dl><dt>Priority</dt><dd>Pending</dd></dl></td>"
        )
    elif case == "different":
        page = page.replace("<dd>Pending</dd>", "<dd>Ready</dd>")
    elif case == "other_record":
        page = page.replace("<dd>Private-777", "<dd>Private-778")
    elif case == "conflicting_action":
        page = page.replace("aria-haspopup", 'aria-label="Transfer" aria-haspopup')
    elif case == "duplicate":
        page = page.replace("</dl>", "<dt>Priority</dt><dd>Pending</dd></dl>")
    site["screens"]["/details"] = page
    checks = ["fields", "entry", "toolbar"] if case != "invalid_proposal" else ["click"]
    choices = [
        1,
        dict(choose="inspect", checks=checks),
        "stop" if case in ("filter", "conflicting_action") else 0,
    ]
    obs, result, turns = direct_session(data, choices, interactive=True)
    assert result["gate"] == gate, (obs["stop"], obs["decisions"], obs["gaps"])
    assert site["requests"].count("/session") == 1 and "/bad" not in site["requests"]
    if case == "invalid_proposal":
        assert obs["stop"] == "invalid_decision" and not result["detail_opened"]
        return
    hints = turns[2]["state"]["inspection"]["hints"]
    assert any(h["kind"] == "filter" and h["role"] == "field" for h in hints)
    assert any(h["kind"] == "tool" and h["label"] == 3 for h in hints)
    if case in ("filter", "conflicting_action"):
        assert not turns[2]["options"] and not result["detail_opened"]
    elif case == "other_record":
        assert obs["stop"] == "identity_mismatch"
    elif case == "duplicate":
        assert obs["stop"] == "detail_field_missing"
    elif case == "inline":
        assert obs["comparison"]["list_source"] == "definition"


def test_display_goal_cli_model_inspects_missing_field_without_guessing(
    site, tmp_path, monkeypatch
):
    from testos_cli import browser_directed

    data = label_goal(site)
    site["screens"]["/details"] = site["screens"]["/details"].replace(
        "<th>Priority ↑", "<th title='Priority'>Progress"
    )
    requests = []

    def ask(config, prompt, payload):
        requests.append(payload)
        if payload["options"]:
            assert payload["options"][0]["kind"] == "navigate"
            return dict(choose=1)
        if payload["state"]["available_checks"]:
            return dict(choose="inspect", checks=["entry", "toolbar", "fields"])
        return dict(choose="stop")

    monkeypatch.setattr(browser_directed, "ask", ask)
    monkeypatch.setenv("TESTOS_VISION_URL", "https://model.example/v1")
    monkeypatch.setenv("TESTOS_VISION_MODEL", "test")
    file, out = tmp_path / "plan.json", tmp_path / "run"
    file.write_text(json.dumps(data))
    cmd = ("session", file, out, "--mode", "model", "--goal", "Compare the field")
    approval = invoke(*cmd)
    assert approval["display_goal"]["actions"] == ["navigate"]
    assert not site["requests"]
    monkeypatch.setenv("TESTOS_UI_USER", "test-role")
    monkeypatch.setenv("TESTOS_UI_PASSWORD", "fake-secret")
    result = invoke(*cmd, "--approve", approval["approval"], code=3)
    assert result["model_calls"] == 3 and result["summary"]["gate"] == "INCONCLUSIVE"
    assert not result["summary"]["detail_opened"]
    assert any(
        h["role"] == "field" and h["kind"] == "header_hint"
        for h in requests[-1]["state"]["inspection"]["hints"]
    )
    for word in ("Private-777", "Browse items", "Pending", "Priority", "/details", "fake-secret"):
        assert word not in json.dumps(requests)
        assert all(word not in f.read_text(encoding="utf8") for f in out.iterdir())
    invoke("session-verify", file, out, result["receipt"])


@pytest.mark.parametrize("changed", [False, True])
def test_redrawn_menu_requires_new_choice(site, monkeypatch, changed):
    from testos_gui.web_session import Session

    data = label_goal(site)
    options = Session.options
    replaced = False

    async def redraw(self, page):
        nonlocal replaced
        offered, bound = await options(self, page)
        if 1 in bound and not replaced:
            replaced = True
            await bound[1][0].evaluate(
                """(e,changed)=>{
                  const a=e.cloneNode(true);
                  if(changed) a.href='/bad';
                  e.replaceWith(a);
                }""",
                changed,
            )
        return offered, bound

    monkeypatch.setattr(Session, "options", redraw)
    obs, result, turns = direct_session(data, [1, 1, 0], interactive=True)
    assert "/bad" not in site["requests"] and site["requests"].count("/session") == 1
    if changed:
        assert obs["stop"] == "control_changed" and not obs["actions"]
        assert result["gate"] == "INCONCLUSIVE"
    else:
        assert result["gate"] == "PASS", obs
        assert len(turns) == 3 and obs["decisions"][:3] == [1, "link_redrawn", 1]
        assert len(obs["actions"]) == 2 and site["requests"].count("/details") == 1


def test_guided_real_read_with_hidden_templates(site):
    data, _ = guided(site)
    obs, result, turns = direct_session(data, [1, "list_controls", 0], interactive=True)
    assert result["gate"] == "PASS", (obs["stop"], obs["gaps"], obs["page_reads"], obs["decisions"])
    assert obs["page_reads"] == [1, 1]
    assert site["requests"].count("/session") == 1 and "/bad" not in site["requests"]
    state = turns[1]["state"]
    assert state["visible_matches"] == state["tables"] == 1
    assert state["hidden_tables"] == 2
    facts = state["table"]
    assert facts["key"] == [1] and facts["field"] == [2]
    assert [(a["column"], a["label"], a["classification"]) for a in facts["controls"]] == [
        (3, 1, "unapproved"),
        (3, 2, "candidate"),
    ]


@pytest.mark.parametrize("case", ["hidden", "decorated_duplicate", "different", "unsafe", "submit"])
def test_guided_gap_keeps_one_session_without_guessing(site, case):
    data, path = guided(site)
    html = site["screens"][path]
    if case == "hidden":
        html = html.replace("State ▼</th>", "Progress</th><th hidden>State</th>")
    elif case == "decorated_duplicate":
        html = html.replace("Tools</th>", "State ↑</th>")
    elif case == "different":
        html = html.replace("State ▼</th>", "State 2</th>")
    elif case == "unsafe":
        html = html.replace(">View</button>", ">Transfer</button>")
    else:
        html = html.replace("<button id=open>", "<button type=submit id=open>")
    site["screens"][path] = html
    obs, result, turns = direct_session(
        data, [1, "pause", "resume", "read_table", "stop"], interactive=True
    )
    assert result["gate"] == "INCONCLUSIVE", obs
    assert obs["stop"] == (
        "detail_not_confirmed" if case in {"unsafe", "submit"} else "column_missing_or_ambiguous"
    ), obs
    assert turns[2]["paused"] and all(not t["options"] for t in turns[1:])
    if case == "hidden":
        table = turns[1]["state"]["table"]
        assert not table["field"] and table["other_labels"][2] == [2] and table["hidden"][1] == 1
    assert site["requests"].count("/session") == 1
    assert "/item/Private-342" not in site["requests"] and "/bad" not in site["requests"]


def test_guided_renamed_link_cannot_navigate(site):
    data, _ = guided(site)
    site["screens"]["/overview"] = '<a href="/other">Browse items</a>'
    obs, result, turns = direct_session(data, ["stop"], interactive=True)
    assert not turns[0]["options"] and not obs["actions"]
    assert result["gate"] == "INCONCLUSIVE" and obs["login"] == "CONFIRMED"
    assert "/other" not in site["requests"] and "/details" not in site["requests"]


def test_guided_changed_login_stops_before_post(site):
    data, _ = guided(site)
    data["guide"]["login_shape"] = "0" * 64
    obs, result, _ = direct_session(data, [])
    assert result["gate"] == "INCONCLUSIVE" and obs["stop"] == "login_page_changed"
    assert "/session" not in site["requests"]


def test_one_login_continuous_assistant_and_reversible_inputs(site):
    data = session_plan(site)
    observed, result, turns = direct_session(
        data, ["pause", "resume", 1, 2, 3, 4, 5, 6, "read_table", 0]
    )
    assert result["gate"] == "PASS", observed
    assert observed["recovery"] == "RESTORED"
    assert len(turns) == 10 and turns[1]["paused"]
    assert turns[0]["state"]["cards"] == 1 and turns[0]["state"]["scrolls"] >= 2
    assert observed["states"][-1]["dialogs"] == 1
    assert site["requests"].count("/session") == site["requests"].count("/item/Private-342") == 1
    assert not site["record"] and "/create" not in site["requests"]


def grid(site):
    site["screens"] = {
        "/home": """<nav>Reports</nav><div role=grid>
        <div role=row><div role=columnheader>Ticket</div><div role=columnheader>Priority</div>
        <div role=columnheader>Actions</div></div>
        <div role=row><div role=gridcell>Private-777</div><div role=gridcell>High</div>
        <div role=gridcell><a href="/details">Details</a></div></div></div>""",
        "/details": "<nav>Reports</nav><main><b>Private-777</b><p>High</p></main>",
    }
    cfg = plan()
    for key in ("interactions", "trial", "checks"):
        cfg.pop(key)
    cfg["views"][1]["ready"] = "main"
    return dict(
        site=cfg,
        compare=dict(
            page=1,
            table="[role=grid]",
            key="Ticket",
            field="Priority",
            opener="a",
            destination=2,
            detail="main",
            detail_key="b",
            detail_field="p",
        ),
    )


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("ambiguous", "column_missing_or_ambiguous"),
        ("unsafe", "detail_not_confirmed"),
        ("different", "identity_mismatch"),
        ("missing", "detail_field_missing"),
        ("expired", "access_denied"),
        ("cancel", "stopped_by_agent"),
        ("invalid", "invalid_decision"),
        ("duplicate", "identity_missing_or_ambiguous"),
    ],
)
def test_session_stops_without_guessing(site, case, reason):
    data = grid(site)
    screens = site["screens"]
    if case == "ambiguous":
        screens["/home"] = screens["/home"].replace("Priority", "Progress")
    elif case == "unsafe":
        data["compare"]["caption"] = "Open"
    elif case == "different":
        screens["/details"] = screens["/details"].replace("777", "778")
    elif case == "missing":
        screens["/details"] = screens["/details"].replace("<p>High</p>", "")
    elif case == "expired":
        del screens["/details"]
        site["fault"] = "expire"
    elif case == "duplicate":
        screens["/home"] = screens["/home"].replace(
            "</a></div></div>",
            "</a></div></div>"
            "<div role=row><div role=gridcell>Private-777</div><div role=gridcell>Low</div>"
            "<div role=gridcell>Other</div></div>",
        )
    decision = {"cancel": "stop", "invalid": False}.get(case, 0)
    obs, summary, _ = direct_session(data, [decision])
    assert obs["stop"] == reason, obs
    assert summary["gate"] == "INCONCLUSIVE" and not summary["verified"]
    assert site["requests"].count("/session") == 1
    assert ("/details" in site["requests"]) == (case in ("different", "missing", "expired"))


def test_session_blocks_unexpected_write(site):
    data = grid(site)
    site["screens"]["/home"] += """<button type=button onclick="document.querySelector(
        'aside').hidden=false; fetch('/create',{method:'POST', body:'x'})">Show</button>
        <aside hidden>Panel</aside>"""
    data["steps"] = [dict(page=1, title="Panel", kind="click", text="Show", appears="aside")]
    data["compare"]["after"] = [1]
    obs, summary, _ = direct_session(data, [1])
    assert obs["gaps"]["outside_scope"] and summary["gate"] == "INCONCLUSIVE"
    assert "/create" not in site["requests"] and "/details" not in site["requests"]


def test_changed_opener_is_not_clicked(site, monkeypatch):
    from testos_gui.web_session import Session

    data = grid(site)
    original = Session.compare

    async def switch(session, rule, binding):
        await session.page.locator("a").evaluate("a=>a.innerText='Changed'")
        await original(session, rule, binding)

    monkeypatch.setattr(Session, "compare", switch)
    obs, summary, _ = direct_session(data, [0])
    assert obs["stop"] == "row_changed" and summary["gate"] == "INCONCLUSIVE"
    assert "/details" not in site["requests"]


def test_model_mismatch_and_verified_session_replay(site, tmp_path, monkeypatch):
    from testos_cli import browser_directed

    data = grid(site)
    data["steps"] = [dict(page=1, title="Inspect collection", kind="wait", target="[role=grid]")]
    data["compare"]["after"] = [1]
    planfile = tmp_path / "plan.json"
    planfile.write_text(json.dumps(data))
    first = tmp_path / "first"
    second = tmp_path / "second"
    records = []

    def model(config, prompt, payload):
        records.append(payload)
        return {"choose": payload["options"][0]["id"]}

    monkeypatch.setattr(browser_directed, "ask", model)
    monkeypatch.setenv("TESTOS_VISION_URL", "https://model.example/v1")
    monkeypatch.setenv("TESTOS_VISION_MODEL", "test")

    def login():
        monkeypatch.setenv("TESTOS_UI_USER", "test-role")
        monkeypatch.setenv("TESTOS_UI_PASSWORD", "fake-secret")

    cmd = ("session", planfile, first, "--mode", "model", "--goal", "Compare one priority")
    approval = invoke(*cmd)["approval"]
    invoke(*cmd, "--approve", "bad", code=2)
    assert not site["requests"] and not records
    original = site["screens"]["/details"]
    site["screens"]["/details"] = original.replace("High", "Low")
    login()
    block = invoke(*cmd, "--approve", approval, code=1)
    assert block["summary"]["failed"] == ["display_mismatch"] and len(records) == 2
    assert records[-1]["options"][0]["kind"] == "compare"
    site["screens"]["/details"] = original
    cmd = ("session", planfile, second, "--previous", first, "--sha", block["receipt"])
    approval = invoke(*cmd)["approval"]
    login()
    passed = invoke(*cmd, "--approve", approval)
    assert passed["summary"]["gate"] == "PASS" and passed["previous_gate"] == "BLOCK"
    assert passed["model_calls"] == 0 and len(records) == 2
    assert (
        invoke("session-verify", planfile, second, passed["receipt"])["parent"] == block["receipt"]
    )
    for word in (
        "fake-secret",
        "test-role",
        "Private-777",
        "/details",
        "private-demo",
        "High",
        "Low",
    ):
        assert word not in json.dumps(records)
        assert all(word not in f.read_text(encoding="utf8") for f in first.iterdir())
    (second / "receipt.json").write_text("{}")
    invoke("session-verify", planfile, second, passed["receipt"], code=2)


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
