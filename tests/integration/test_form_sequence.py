"""Evidence preservation, stop behavior and recovery across real browser submissions."""

import asyncio
import json
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

import pytest
from testos_cli.form_check import check, read_result
from testos_cli.form_planner import catalog, observe, opened
from testos_cli.local_fixture import Fixture, create
from testos_cli.mcp_server import create_server
from testos_cli.professional import dispatch
from testos_contracts.form import FormSequence
from testos_contracts.form_shape import Binding, Move
from typer.testing import CliRunner

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium"
)
BASE = Path(__file__).resolve().parents[2] / "testing/form_example"
APP = (BASE / "lifecycle.py").read_text(encoding="utf8")
PLAN = FormSequence.model_validate_json((BASE / "sequence.json").read_bytes())


@pytest.fixture()
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    source = tmp_path / "seed.db"
    with closing(sqlite3.connect(source)) as db:
        db.executescript(
            "CREATE TABLE samples(id INTEGER PRIMARY KEY,score INTEGER);"
            "INSERT INTO samples VALUES(1,2),(2,3);"
        )
    key = create(tmp_path, source, create(tmp_path, source, "")["digest"])["fixture"]
    return tmp_path, tmp_path / "harness.py", key


@pytest.mark.parametrize(
    ("fault", "gate", "count"),
    [
        ("stale", "BLOCK", 2),
        ("swap", "BLOCK", 2),
        ("missing_api", "INCONCLUSIVE", 2),
        ("lost", "INCONCLUSIVE", 2),
        ("skip_delete", "BLOCK", 3),
    ],
)
def test_sequence(project, fault, gate, count):
    root, adapter, key = project
    adapter.write_text(APP.replace('FAULT = "none"', f'FAULT = "{fault}"'), encoding="utf8")

    def trial(*original):
        args = (root, PLAN, adapter, key)
        proposal = check(*args, "", *original)
        assert proposal["status"] == "PREVIEW" and "3 POSTs" in proposal["effect"]
        item = check(*args, proposal["approve"], *original)
        assert item["evidence"]["recovery"] in ("RESTORED", "UNCHANGED")
        assert Fixture(root, key).matches()
        assert read_result(root, item["id"], item["sha"])["result"] == item["result"]
        return item

    bad = trial()
    assert bad["result"]["gate"] == gate, bad["evidence"]
    assert len(bad["evidence"]["steps"]) == count
    assert bad["result"]["steps"][0]["business"] == "PASS"
    if count < 3:
        assert bad["result"]["steps"][2]["business"] == "NOT_RUN"
    if fault == "stale":
        adapter.write_text(APP, encoding="utf8")
        good = trial(bad["id"], bad["sha"])
        assert good["result"]["gate"] == "PASS"
        assert good["result"]["release"] == "UNDECIDED"
        assert [x["after"]["api"] for x in good["evidence"]["steps"]] == [12, 9, 5]
        assert [x["before"]["result_page"] for x in good["evidence"]["steps"]] == [5, 12, 9]
        (Path(bad["folder"]) / "report.json").write_text("{}")
        with pytest.raises(ValueError):
            read_result(root, good["id"], good["sha"])


def test_workflow_handoff_and_recheck(project):
    from testos_cli.form_workflow import register
    from testos_cli.professional import dispatch

    root, adapter, key = project
    adapter.write_text(APP, encoding="utf8")
    reference = register(root, check(root, PLAN, adapter, key, ""))
    req = dict(root=str(root), ref=reference, url="")
    assert dispatch(root, dict(req, action="open"))["fixture"] == key
    preview = dispatch(root, dict(req, action="verify_preview"))
    assert len(preview["scope"]["steps"]) == 3
    call = dict(req, action="verify_run", approved=preview["digest"])
    for wrong in (
        dict(call, approved=""),
        dict(call, action="verify_preview"),
        dict(call, action="load_run"),
        dict(call, url="http://127.0.0.1:8000"),
    ):
        with pytest.raises(ValueError):
            dispatch(root, wrong)
    adapter.write_text(APP + "# changed", encoding="utf8")
    with pytest.raises(ValueError):
        dispatch(root, call)
    adapter.write_text(APP, encoding="utf8")
    done = dispatch(root, call)
    assert done["kind"] == "form" and done["result"]["gate"] == "PASS"
    assert done["result"]["plan"] == preview["digest"] and Fixture(root, key).matches()
    read = dict(
        root=str(root), action="result", kind="form", id=done["result"]["id"], sha=done["sha"]
    )
    assert dispatch(root, read)["gate"] == "PASS"
    with pytest.raises(FileExistsError):
        dispatch(root, call)
    with pytest.raises(ValueError):
        dispatch(root, dict(read, sha="a" * 64))


def rule(metric="total"):
    return Binding(
        source="approved_v1",
        role="editor",
        entry="/home",
        result="/overview",
        readback="/summary",
        api_field=["sum"],
        metric=metric,
        table="samples",
        key="id",
        column="score",
        pages={"create": "/new", "update": "/edit", "delete": "/remove"},
    )


def setup(project, code=APP, metric="total"):
    root, adapter, key = project
    adapter.write_text(code, encoding="utf8")
    req = (root, adapter.name, key, rule(metric))
    pin = observe(*req)
    assert pin["status"] == "PREVIEW" and not catalog(root)["profiles"]
    with pytest.raises(ValueError):
        observe(*req, "b" * 64)
    result = observe(*req, pin["digest"])
    assert result["recovery"] == "UNCHANGED"
    assert result["profile"] == catalog(root)["profiles"][0]["profile"]
    return result["profile"]


def test_interleaved_records(project):
    root, adapter, key = project
    source = setup(project)
    rows = [
        dict(operation=name, slot=k, value=v)
        for name, k, v in (
            ("create", 1, 2),
            ("create", 2, 9),
            ("update", 1, 3),
            ("delete", 1, None),
        )
    ]
    draft = dispatch(root, dict(root=str(root), action="form_compile", profile=source, moves=rows))
    assert draft["execution"] == "NOT_RUN"
    assert [p["total"] for p in draft["projected"]] == [7, 16, 17, 14]
    assert Fixture(root, key).matches()
    request = dict(root=str(root), ref=draft["workflow"])
    view = dispatch(root, dict(request, action="verify_preview"))
    assert view["scope"]["plan"]["version"] == 3
    action = dict(request, action="verify_run", approved=view["digest"])
    result = dispatch(root, action)
    saved = read_result(root, result["result"]["id"], result["sha"])
    assert saved["result"]["gate"] == "PASS", saved["evidence"]
    assert [s["after"]["api"] for s in saved["evidence"]["steps"]] == [7, 16, 17, 14]
    assert Fixture(root, key).matches()
    with pytest.raises(FileExistsError):
        dispatch(root, action)
    with pytest.raises(ValueError):
        dispatch(
            root,
            dict(root=str(root), action="form_compile", profile=source, moves=rows + [rows[2]]),
        )
    adapter.write_text(APP + "# changed", encoding="utf8")
    assert catalog(root) == dict(profiles=[], stale=1)


def test_agent_draft_and_cli_count(project):
    from testos_cli.main import app

    root, adapter, key = project
    source = setup(project, APP.replace("sum(score)", "count(*)"), "rows")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    server = create_server(project=root, local_only=True, measurement="source:" + source)

    def ask(actions):
        return asyncio.run(server.call_tool("draft_form_actions", dict(actions=actions)))[1]

    assert ask([])["metric"] == "rows"
    assert ask([dict(operation="create", slot=1, value=9)])["status"] == "DRAFT"
    assert ask([dict(operation="delete", slot=1)])["status"] == "INCOMPLETE"
    assert ask([dict(operation="create", slot=1, value=10)])["status"] == "INCOMPLETE"
    out = root / "draft.json"
    cli = CliRunner().invoke(
        app,
        [
            "form-plan",
            "--project",
            str(root),
            "--profile",
            source,
            "--step",
            "create:1:9",
            "--export",
            str(out),
        ],
    )
    assert cli.exit_code == 0, cli.output
    assert json.loads(out.read_bytes())["version"] == 3
    req = dict(root=str(root), ref=json.loads(cli.stdout)["workflow"])
    pin = dispatch(root, dict(req, action="verify_preview"))
    result = dispatch(root, dict(req, action="verify_run", approved=pin["digest"]))
    assert result["result"]["gate"] == "PASS" and Fixture(root, key).matches()


def test_layout_change_blocks_submission(project):
    root, adapter, key = project
    source = setup(project)
    data = opened(root, source)
    data["forms"]["create"]["fields"]["score"]["high"] = 11
    from testos_cli.form_check import check
    from testos_cli.form_planner import compile_steps

    plan = compile_steps(data, [Move(operation="create", slot=1, value=4)])
    pin = check(root, plan, adapter, key, "")
    item = check(root, plan, adapter, key, pin["approve"])
    assert item["result"]["gate"] == "INCONCLUSIVE"
    entry = item["evidence"]["steps"][0]
    assert "control_changed" in entry["gaps"] and "posts" not in entry
    assert Fixture(root, key).matches()


def test_mutating_get_is_restored(project):
    root, adapter, key = project
    changed = APP.replace(
        'if path == "/home":',
        'if path == "/home":\n'
        '                    db.execute("UPDATE samples SET score=777")\n'
        "                    db.commit()",
    )
    with pytest.raises(ValueError, match="GET changed"):
        setup(project, changed)
    assert Fixture(root, key).matches() and not catalog(root)["profiles"]


def test_changed_control_types_and_nonmatching_evidence(project):
    from testos_cli.form_planner import compile_steps
    from testos_kernel.form import evaluate

    root, adapter, key = project
    html = (
        '<select name="score" required><option value="-5">A</option>'
        '<option value="4">B</option></select>'
        '<input name="note" type="email" minlength="38" maxlength="45">'
    )
    code = (
        APP.replace(
            '<input name="score" type="number" min="1" max="9"><input name="note">',
            html,
        )
        .replace("score", "quantity")
        .replace("/new", "/append")
        .replace("/edit", "/modify")
    )
    adapter.write_text(code, encoding="utf8")
    with closing(sqlite3.connect(root / "orders.db")) as db:
        db.executescript(
            "CREATE TABLE samples(id INTEGER PRIMARY KEY, quantity INTEGER);"
            "INSERT INTO samples VALUES (12,20),(18,30);"
        )
    seed = root / "orders.db"
    key = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    spec = rule().model_dump()
    spec.update(column="quantity", pages={"create": "/append", "update": "/modify"})
    request = (root, adapter.name, key, Binding.model_validate(spec))
    source = observe(*request, observe(*request)["digest"])
    assert source["first"] == 19 and source["bounds"]["create"]["samples"] == [-5, 4]
    profile = opened(root, source["profile"])
    plan = compile_steps(
        profile,
        [Move(operation="create", slot=1, value=-5), Move(operation="update", slot=1, value=4)],
    )
    assert len(plan.steps[0].synthetic()["note"]) == 38
    preview = check(root, plan, adapter, key, "")
    result = check(root, plan, adapter, key, preview["approve"])
    assert result["result"]["gate"] == "PASS" and Fixture(root, key).matches()
    assert [s["after"]["api"] for s in result["evidence"]["steps"]] == [45, 54]
    evidence = result["evidence"]
    del evidence["steps"][-1]["control"]
    assert evaluate(result["scope"], evidence)["gate"] == "INCONCLUSIVE"
