"""Playwright + temporary native forms. No public host, model credentials or real records."""

import asyncio
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from testos_cli import browser_choice, browser_directed, professional
from testos_cli.browser_case import history, read_case, repair, replay, store, survey
from testos_cli.local_fixture import Fixture, create
from testos_cli.main import app
from testos_cli.mcp_server import create_server
from testos_contracts.browser_case import BrowserRule
from testos_kernel.browser_case import evaluate
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="Chromium")
PROGRAM = (Path(__file__).resolve().parents[2] / "testing/form_example/text.py").read_text(
    encoding="utf8"
)


@pytest.fixture()
def case(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(root / "records"))
    source = root / "seed.db"
    with closing(sqlite3.connect(source)) as db:
        db.executescript(
            "CREATE TABLE notes(ref INTEGER PRIMARY KEY,content TEXT);"
            "INSERT INTO notes VALUES (5,'Reference');"
        )
    key = create(root, source, create(root, source, "")["digest"])["fixture"]
    rule = BrowserRule(
        source="brief",
        entry="/notes",
        role="writer",
        create="/add",
        edit="/change/{id}",
        delete="/drop/{id}",
        sample=5,
        table="notes",
        key="ref",
        fields={"memo": "content"},
    )
    return root, key, "adapter.py", rule


def install(case, fault="none"):
    root, key, name, rule = case
    (root / name).write_text(
        PROGRAM.replace('FAULT = "none"', f'FAULT = "{fault}"'), encoding="utf8"
    )
    draft = survey(*case)
    assert draft["writes"] == []
    return survey(*case, draft["approve"])


def run(case, ref, parent=""):
    root, key, *_ = case
    approval = replay(root, ref, parent=parent)["approve"]
    result = replay(root, ref, approval, parent)
    assert Fixture(root, key).matches()
    assert read_case(root, result["ref"])["status"] == result["status"]
    assert result["evidence"]["recovery"] == "RESTORED"
    return result


@pytest.mark.parametrize(
    "fault,stop,gate",
    [("silent", False, "BLOCK"), ("none", True, "INCONCLUSIVE"), ("none", False, "PASS")],
)
def test_directed_workflow(case, monkeypatch, fault, stop, gate):
    root, key, *_ = case
    source = install(case, fault)["ref"]
    model = dict(url="https://example.invalid", model="offline")
    sent = []

    def fake(base, config, body, headers):
        sent.append(body["messages"][1]["content"])
        if len(sent) == 1:
            return json.dumps(
                dict(
                    actions=[
                        dict(operation="create", values=dict(f1="ExampleOne")),
                        dict(operation="update", values=dict(f1="ExampleTwo")),
                    ]
                )
            )
        if stop:
            return '{"action":"submit","ids":[]}'
        data = json.loads(sent[-1])
        return json.dumps(dict(action=data["available"][0], ids=data["pending"]))

    monkeypatch.setattr(browser_directed, "_request", fake)

    def call(action, **options):
        return professional.dispatch(root, dict(action=action, root=str(root), **options), model)

    assert call("text_sources")["items"][0]["ref"] == source
    proposal = dict(source=source, goal="Create and edit a fictional record")
    pin = call("text_propose", **proposal)["approve"]
    with pytest.raises(ValueError):
        call("text_propose", source=source, goal="Changed", approved=pin)
    assert not sent
    draft = call("text_propose", **proposal, approved=pin)
    assert draft["execution"] == "NOT_RUN"
    with pytest.raises(FileExistsError):
        call("text_propose", **proposal, approved=pin)
    ref = draft["workflow"]
    assert call("open", ref=ref)["fixture"] == key
    preview = call("verify_preview", ref=ref)
    assert preview["max_calls"] == 4 and len(sent) == 1
    with pytest.raises(ValueError):
        call("verify_run", ref=ref, approved=pin)
    model["model"] = "changed"
    with pytest.raises(ValueError):
        call("verify_run", ref=ref, approved=preview["digest"])
    model["model"] = "offline"
    done = call("verify_run", ref=ref, approved=preview["digest"])
    assert done["kind"] == "browser"
    result = done["result"]
    assert result["gate"] == gate and result["release"] == "UNDECIDED"
    assert result["recovery"] == ("UNCHANGED" if stop else "RESTORED")
    assert Fixture(root, key).matches()
    if stop:
        assert result["stops"] == ["outside_offer"]
        assert all(s["business"] == "NOT_RUN" for s in result["lifecycle"])
        record = read_case(root, result["id"] + ":" + done["sha"])
        assert not any(e["method"] == "POST" for e in record["evidence"]["requests"])
    else:
        assert [s["business"] for s in result["lifecycle"]] == ["PASS", gate]
    with pytest.raises(FileExistsError):
        call("verify_run", ref=ref, approved=preview["digest"])
    assert professional.evidence(root, done["kind"], result["id"], done["sha"]) == result
    with pytest.raises(ValueError):
        replay(root, source, parent=result["id"] + ":" + done["sha"])
    assert len(sent) == (2 if stop else 5)
    assert not any(
        v in str(sent) for v in ("ExampleOne", "ExampleTwo", "/notes", "memo", "Reference")
    )


@pytest.mark.parametrize(
    "fault,status,count",
    [
        ("other", "BLOCK", 2),
        ("silent", "BLOCK", 2),
        ("display", "BLOCK", 1),
        ("drift", "INCONCLUSIVE", 1),
    ],
)
def test_failures(case, fault, status, count):
    source = install(case, fault)
    result = run(case, source["ref"])
    assert result["status"] == status
    events = result["evidence"]
    assert len(events["steps"]) == count
    assert [r["method"] for r in events["requests"]].count("POST") == count
    if fault == "drift":
        assert events["drift"]["repair"] == "review_layout"
        root, _, name, _ = case
        (root / name).write_text(
            PROGRAM.replace('FAULT = "none"', 'FAULT = "moved"'), encoding="utf8"
        )
        review = repair(root, result["ref"])
        assert review["writes"] == []
        repaired = repair(root, result["ref"], review["approve"])
        assert repaired["status"] == "READY" and repaired["evidence"]["proposed_positions"]
        second = run(case, repaired["ref"], result["ref"])
        assert second["status"] == "PASS"
        assert second["scope"]["parent"] == result["ref"]
        assert history(root)["items"][0]["ref"] == second["ref"]
        assert read_case(case[0], result["ref"])["status"] == "INCONCLUSIVE"
        assert second["scope"]["script"] != result["scope"]["script"]


@pytest.mark.parametrize("fault", ["read", "hidden"])
def test_deny_survey(case, fault):
    result = install(case, fault)
    assert result["status"] == "INCOMPLETE" and result["execution"] == "NOT_RUN"
    assert all(x["method"] == "GET" for x in result["evidence"]["requests"])
    assert Fixture(*case[:2]).matches()
    with pytest.raises(ValueError):
        replay(case[0], result["ref"])


def test_cli_and_mcp(case):
    root, key, name, _ = case
    (root / name).write_text(PROGRAM, encoding="utf8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    runner = CliRunner()

    def invoke(*args):
        reply = runner.invoke(app, [*args, "--project", str(root)])
        assert reply.exit_code == 0, reply.output
        return json.loads(reply.stdout)

    args = (
        "browser-survey",
        key,
        name,
        "brief",
        "writer",
        "/notes",
        "/add",
        "/change/{id}",
        "5",
        "notes",
        "ref",
        "--field",
        "memo=content",
        "--delete",
        "/drop/{id}",
    )
    source = invoke(*args, "--approve", invoke(*args)["approve"])
    assert source["status"] == "READY"
    assert "Reference" not in str(source)
    args = ("browser-run", source["ref"])
    draft = invoke(*args)
    item = invoke(*args, "--approve", draft["approve"])
    assert item["status"] == "PASS"
    assert [s["id"] for s in item["evidence"]["steps"]] == [6, 6, 6]
    with pytest.raises((ValueError, FileExistsError)):
        replay(root, source["ref"], draft["approve"])
    path = root / "example.py"
    result = invoke("browser-result", item["ref"], "--export", str(path))
    assert result["result"]["gate"] == "PASS"
    compile(path.read_text(), str(path), "exec")
    assert ".fill(" in path.read_text() and ".click()" in path.read_text()

    server = create_server(project=root, local_only=True, measurement="browser:" + item["ref"])

    def ask():
        return asyncio.run(server.call_tool("get_browser_result", {}))[1]

    assert ask()["gate"] == "PASS" and "/notes" not in str(ask())
    del result["evidence"]["steps"][1]["ui"]
    assert evaluate(result["scope"], result["evidence"])["gate"] == "INCONCLUSIVE"
    artifact = store(root, source["id"]) / "steps.py"
    artifact.write_text("raise AssertionError", encoding="utf8")
    with pytest.raises(ValueError):
        replay(root, source["ref"])
    assert ask()["gate"] == "INCONCLUSIVE"
    assert history(root)["invalid"] == 2


def test_adaptive_inspection_no_delete(case, monkeypatch):
    root, key, name, rule = case
    (root / name).write_text(PROGRAM, encoding="utf8")
    (root / name).write_text(
        PROGRAM.replace('FAULT = "none"', 'FAULT = "indirect"'), encoding="utf8"
    )
    args = root, key, name, rule.model_copy(update={"delete": None, "via": ["/more", "/menu"]})
    seen = []
    model = dict(url="https://provider.invalid/v1", secret="", model="offline")

    def decide(_, __, body, ___):
        data = json.loads(body["messages"][1]["content"])
        seen.append(data)
        return json.dumps({"action": data["available"][-1]})

    monkeypatch.setattr(browser_choice, "_request", decide)
    preview = survey(*args, model=model)
    assert not seen
    source = survey(*args, preview["approve"], model=model)
    assert seen == [
        dict(available=["A", "B"], observed={}),
        dict(available=["A"], observed={"B": ["input"]}),
    ]
    result = run(case, source["ref"])
    assert result["status"] == "PASS" and len(result["evidence"]["steps"]) == 2
    assert len(seen) == 2
    assert result["scope"]["via"] == ["/menu", "/more"]


def test_changed_approval(case):
    source = install(case)
    root, _, name, _ = case
    grant = replay(root, source["ref"])["approve"]
    with pytest.raises(ValueError):
        replay(root, source["ref"], grant + "1")
    (root / name).write_text(PROGRAM + "\n", encoding="utf8")
    with pytest.raises(ValueError):
        replay(root, source["ref"], grant)
    assert not store(root, grant.split(".")[0]).exists()


def test_generated_steps_in_offline_chromium(case):
    """Only import a fresh test-generated module in this fixture, never a user script."""
    import runpy
    from urllib.parse import parse_qsl

    from playwright.sync_api import sync_playwright
    from testos_contracts.browser_case import TextForm
    from testos_gui.browser_case import OfflinePage, render

    root, _, _, rule = case
    approved = install(case)
    forms = {k: TextForm.model_validate(v) for k, v in approved["evidence"]["forms"].items()}
    script = root / "trusted_example.py"
    script.write_text(render(rule, forms), encoding="utf8")
    submit = runpy.run_path(str(script))["submit"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        tab = OfflinePage(browser)
        for op in rule.operations():
            path = rule.path("create" if op == "create" else "update", 22)
            tab.load(
                path,
                '<form method="post"><input name="memo"><button>Store</button></form>'
                '<form method="post" action="/drop/22"><button>Drop</button></form>',
            )
            shape = forms[op]
            values = shape.values(rule, op)
            body = tab.capture(
                rule.path(op, 22), shape, values, lambda page, _, __, op=op: submit(page, op)
            )
            assert dict(parse_qsl(body.decode())) == values
        browser.close()


def test_refuse_out_of_scope_and_replaced_audit(case, monkeypatch):
    root, _, name, _ = case
    model = dict(url="https://provider.invalid", model="offline", secret="")
    (root / name).write_text(PROGRAM, encoding="utf8")
    monkeypatch.setattr(browser_choice, "_request", lambda *args: '{"action":"submit"}')
    draft = survey(*case, model=model)
    row = survey(*case, draft["approve"], model)
    assert row["status"] == "INCOMPLETE" and len(row["evidence"]["requests"]) == 1
    assert row["evidence"]["decisions"][0]["decision"] == "stop"
    assert row["evidence"]["recovery"] == "UNCHANGED"
    source = install(case)
    audit = next((store(root, source["id"]) / "agent-audit").glob("*/*.json"))
    audit.write_text("{}", encoding="utf8")
    with pytest.raises((KeyError, ValueError)):
        replay(root, source["ref"])


def test_unlisted_link_stops_before_following(case):
    row = install(case, "indirect")
    assert row["status"] == "INCOMPLETE" and row["evidence"]["steps"] == []
    assert [req["method"] for req in row["evidence"]["requests"]] == ["GET"]
