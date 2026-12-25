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


def test_approved_agent_lifecycle(project):
    from testos_cli import agent_kit
    from testos_cli.form_workflow import register
    from testos_cli.local_retest import read, write
    from testos_cli.project_scan import fingerprint

    root, adapter, key = project
    adapter.write_text(APP, encoding="utf8")
    reference = register(root, check(root, PLAN, adapter, key, ""))
    plan = root / "testos.json"
    target = root / "session"
    write(plan, dict(format="agent-plan/1", form=reference))
    preview = agent_kit.issue(plan, target, None, None, None)
    agent_kit.issue(plan, target, preview["approval_digest"], None, None)
    run = agent_kit.Session(target, fingerprint(read(target / "grant.json")))
    result = run.run()
    assert result == run.result() and result["gate"] == "PASS"
    assert result["stages"][0]["recovery"] == "RESTORED" and Fixture(root, key).matches()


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


def reviewed_records(project, fault, *, doubled=False, interleaved=False):
    from testos_cli.form_planner import compile_steps
    from testos_contracts.form import RecordExpectations

    root, adapter, key = project
    source = setup(project, APP.replace('FAULT = "none"', f'FAULT = "{fault}"'))
    rule_file = BASE / "record-expectations.json"
    raw = json.loads(rule_file.read_bytes())
    if interleaved:
        raw["steps"] = [entry for s in raw["steps"] for entry in (s, dict(s, slot=2))]
    if doubled:
        for change in raw["steps"]:
            if change["expected"] is not None:
                change["expected"] *= 2
    expectations = RecordExpectations.model_validate(raw)
    moves = [Move(operation=s.operation, slot=s.slot, value=s.input) for s in expectations.steps]
    item = opened(root, source)
    return source, compile_steps(item, moves), compile_steps(item, moves, expectations)


def trial_records(project, plan, *original):
    root, adapter, key = project
    args = root, plan, adapter, key
    preview = check(*args, "", *original)
    result = check(*args, preview["approve"], *original)
    assert result["evidence"]["recovery"] in ("RESTORED", "UNCHANGED")
    assert Fixture(root, key).matches()
    assert read_result(root, result["id"], result["sha"])["result"] == result["result"]
    return result


def test_record_page_swap_control_and_repair(project):
    from testos_cli.main import app
    from testos_cli.project_scan import fingerprint
    from testos_kernel.form import evaluate

    root, adapter, key = project
    source, legacy, plan = reviewed_records(project, "page_swap")
    out = root / "reviewed.json"
    args = [
        "form-plan",
        "--project",
        str(root),
        "--profile",
        source,
        "--expectations",
        str(BASE / "record-expectations.json"),
    ]
    mismatch = CliRunner().invoke(app, args + ["--step", "create:1:8"])
    assert mismatch.exit_code == 2 and Fixture(root, key).matches()
    cli = CliRunner().invoke(app, args + ["--export", str(out)])
    assert cli.exit_code == 0, cli.output
    draft = json.loads(cli.stdout)
    assert draft["execution"] == "NOT_RUN" and draft["rule_sha"] == fingerprint(
        draft["expectations"]
    )
    assert json.loads(out.read_bytes()) == plan.model_dump()
    req = dict(root=str(root), ref=draft["workflow"])
    preview = dispatch(root, dict(req, action="verify_preview"))
    assert preview["scope"]["plan"] == plan.model_dump()
    assert trial_records(project, legacy)["result"]["gate"] == "PASS"
    changed = plan.model_dump()
    changed["expectations"]["revision"] += 1
    with pytest.raises(ValueError, match="Approval changed"):
        check(root, FormSequence.model_validate(changed), adapter, key, preview["digest"])
    run = dispatch(root, dict(req, action="verify_run", approved=preview["digest"]))
    bad = read_result(root, run["result"]["id"], run["sha"])
    assert bad["result"]["gate"] == "BLOCK", bad["evidence"]
    assert bad["evidence"]["recovery"] == "RESTORED" and Fixture(root, key).matches()
    assert set(run["result"]["discrepancies"]) == {
        "1.after.page_records.target_sha",
        "1.after.page_records.keyed_sha",
    }
    assert len(bad["evidence"]["steps"]) == 1
    review = run["result"]["record_review"]
    assert review[0]["after"] == dict(page="BLOCK", api="PASS", database="PASS")
    assert review[0]["rule_sha"] == draft["rule_sha"] and review[1]["before"]["page"] == "NOT_RUN"
    original = bad["id"], run["sha"]
    with pytest.raises(ValueError):
        check(root, legacy, adapter, key, "", *original)
    adapter.write_text(APP, encoding="utf8")
    repaired = trial_records(project, plan, *original)
    assert repaired["result"]["gate"] == "PASS" and repaired["result"]["release"] == "UNDECIDED"
    assert repaired["scope"] == bad["scope"] and repaired["adapter_sha"] != bad["adapter_sha"]
    from testos_cli.form_workflow import summary

    diff = summary(root, repaired["id"], repaired["sha"])["comparison"]
    assert diff["original"] == bad["id"]
    assert "1.after.page_records.target_sha" in diff["now_passing"]
    assert not diff["still_blocked"] + diff["newly_blocked"] + diff["unconfirmed"]
    offline = CliRunner().invoke(
        app, ["form-result", repaired["id"], "--project", str(root), "--sha", repaired["sha"]]
    )
    assert offline.exit_code == 0, offline.output
    assert json.loads(offline.stdout)["comparison"] == diff
    assert json.loads(offline.stdout)["record_review"][0]["after"]["page"] == "PASS"
    assert read_result(root, *original)["result"]["gate"] == "BLOCK"
    scope = repaired["scope"]
    observed = repaired["evidence"]
    observed["recovery"] = "FAILED"
    assert evaluate(scope, observed)["gate"] == "INCONCLUSIVE"
    observed["recovery"] = "RESTORED"
    del observed["steps"][-1]["after"]["api_records"]
    assert evaluate(scope, observed)["gate"] == "INCONCLUSIVE"
    del scope["steps"][-1]["record"]
    with pytest.raises(ValueError, match="Sequence scope changed"):
        evaluate(scope, observed)


@pytest.mark.parametrize(
    ("fault", "gate", "posts", "field"),
    [
        ("api_swap", "BLOCK", 1, "after.api_records.target_sha"),
        ("bad_before", "INCONCLUSIVE", 0, "before.api_records.rows"),
        ("missing_rows", "INCONCLUSIVE", 1, "after.api_records.rows"),
        ("transform", "BLOCK", 1, "after.database_records.target_sha"),
    ],
)
def test_record_divergence_and_missing_proof(project, fault, gate, posts, field):
    _, _, plan = reviewed_records(project, fault)
    result = trial_records(project, plan)
    assert result["result"]["gate"] == gate, result["evidence"]
    assert result["result"]["checks"]["1." + field] == gate
    if fault == "missing_rows":
        assert result["evidence"]["steps"][0]["gaps"] == ["after_api_records_unavailable"]
        assert result["result"]["checks"]["1.after.page_records.keyed_sha"] == "PASS"
    assert len(result["evidence"]["steps"]) == 1
    assert result["evidence"]["steps"][0].get("posts", 0) == posts
    assert result["result"]["steps"][1]["business"] == "NOT_RUN"


def test_record_transformed_interleaved(project):
    _, _, plan = reviewed_records(project, "transform", doubled=True, interleaved=True)
    assert plan.steps[0].fields["score"] == 7 and plan.steps[2].before == 14
    assert plan.steps[2].after == 8 and plan.steps[4].before == 8
    run = trial_records(project, plan)
    assert run["result"]["gate"] == "PASS", run["evidence"]
    assert [s["slot"] for s in run["result"]["steps"]] == [1, 2] * 3
    assert [s["after"]["api"] for s in run["evidence"]["steps"]] == [19, 33, 27, 21, 13, 5]
    assert all(not s["after"]["page_records"]["present"] for s in run["evidence"]["steps"][4:])
    assert all("items" not in s["after"] for s in run["evidence"]["steps"])


def test_record_table_limits_and_visibility():
    from playwright.sync_api import sync_playwright
    from testos_cli.form_check import record_proof
    from testos_cli.local_verification import browser_pin
    from testos_contracts.form import RecordExpectations
    from testos_gui.form import read_pairs
    from testos_gui.form_scan import document

    rules = RecordExpectations.model_validate_json((BASE / "record-expectations.json").read_bytes())
    header = "<thead><tr><th>First</th><th>Second</th></tr></thead>"
    row = "<tr><td>9007199254740993</td><td>-2</td></tr>"
    table = f'<table id="entries">{header}<tbody>{row}</tbody></table>'
    executable = browser_pin()[1]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable)
        try:
            with document(browser, table) as page:
                assert read_pairs(page, rules) == [(9007199254740993, -2)]
                page.set_content(table.replace(row, ""))
                assert read_pairs(page, rules) == []
                for bad in (
                    table + table,
                    table.replace(row, row * 2),
                    table.replace(row, row * 257),
                    table.replace("-2", "-2.0"),
                    table.replace("-2", "<i>-2</i>"),
                    table.replace(row, "<tr><td>2</td></tr>"),
                    table.replace("<tbody>", "<tbody hidden>"),
                    table.replace("<td>", "<td aria-hidden=true>"),
                    table.replace("<td>", "<td colspan=2>"),
                    table.replace("<td>", "<td style='opacity:0'>"),
                    table.replace("entries", "missing"),
                ):
                    page.set_content(bad)
                    with pytest.raises(ValueError):
                        record_proof(read_pairs(page, rules), 1)
        finally:
            browser.close()


@pytest.mark.parametrize(
    ("fault", "expected", "gate"),
    [
        ("transform", "2,18", "PASS"),
        ("page_swap", "same", "BLOCK"),
    ],
)
def test_auto_plan_from_discovery_to_readback(project, fault, expected, gate):
    from testos_cli.main import app

    root, adapter, key = project
    profile = setup(project, APP.replace('FAULT = "none"', f'FAULT = "{fault}"'))
    export = root / "reviewed.json"
    base = ["form-plan", "--project", str(root), "--profile", profile, "--generate", "delete"]
    cli = CliRunner()
    ask = cli.invoke(app, [*base, "--export", str(export)])
    assert ask.exit_code == 0, ask.output
    pending = json.loads(ask.stdout)
    assert pending["status"] == "NEEDS_REVIEW" and pending["execution"] == "NOT_RUN"
    assert [row["value"] for row in pending["actions"]] == [1, 9, None]
    payload = dict(
        action="form_generate",
        root=str(root),
        profile=profile,
        generate="delete",
        records=1,
        updates=1,
    )
    assert dispatch(root, payload) == pending
    for extra in (
        dict(approved="yes"),
        dict(updates=True),
        dict(rule_revision=0),
        dict(records=2, updates=3),
        dict(url="https://example.invalid"),
    ):
        with pytest.raises(ValueError):
            dispatch(root, dict(payload, **extra))
    assert not export.exists() and "workflow" not in pending
    assert not list((root / "records").rglob("form-plans/*.json"))
    for flags in (["--step", "create:1:1"], ["--expectations", "unused"]):
        assert cli.invoke(app, [*base, *flags]).exit_code == 2
    more = ["--page-rows", "entries:0:1", "--api-rows", "items:ref:amount"]
    partial = cli.invoke(app, [*base, *more])
    assert [q["option"] for q in json.loads(partial.stdout)["questions"]] == ["--expected"]
    ready = cli.invoke(app, [*base, *more, "--expected", expected, "--export", str(export)])
    assert ready.exit_code == 0, ready.output
    draft = json.loads(ready.stdout)
    assert (
        dispatch(
            root,
            dict(payload, expected=expected, page_rows="entries:0:1", api_rows="items:ref:amount"),
        )
        == draft
    )
    assert draft["execution"] == "NOT_RUN" and Fixture(root, key).matches()
    plan = json.loads(export.read_bytes())
    assert plan["version"] == 4 and len(plan["steps"]) == 3
    req = dict(root=str(root), ref=draft["workflow"])
    preview = dispatch(root, dict(req, action="verify_preview"))
    assert preview["scope"]["plan"] == plan
    with pytest.raises(ValueError):
        dispatch(root, dict(req, action="verify_run", approved=""))
    run = dispatch(root, dict(req, action="verify_run", approved=preview["digest"]))
    assert run["result"]["gate"] == gate, run["result"]
    assert run["result"]["release"] == "UNDECIDED"
    assert run["result"]["recovery"] == "RESTORED" and Fixture(root, key).matches()
    record = read_result(root, run["result"]["id"], run["sha"])
    assert len(record["evidence"]["steps"]) == (1 if gate == "BLOCK" else 3)
    if gate == "BLOCK":
        assert run["result"]["record_review"][0]["after"] == dict(
            page="BLOCK", api="PASS", database="PASS"
        )


def test_review_template_is_incomplete_until_a_reviewer_supplies_the_rule(project):
    from testos_cli.main import app

    root, _, key = project
    profile = setup(project)
    cli = CliRunner()
    base = ["form-plan", "--project", str(root), "--profile", profile]
    draft, output = root / "review.json", root / "compiled.json"
    generate = [*base, "--generate", "delete", "--review-template", str(draft)]
    for other in (["--expected", "same"], ["--export", str(output)], ["--step", "create:1:2"]):
        assert cli.invoke(app, [*generate, *other]).exit_code == 2
        assert not draft.exists() and not output.exists()
    result = cli.invoke(app, generate)
    assert result.exit_code == 0, result.output
    info = json.loads(result.stdout)
    assert info["review_template"] == "INCOMPLETE" and info["execution"] == "NOT_RUN"
    assert "workflow" not in info
    original = draft.read_bytes()
    assert cli.invoke(app, generate).exit_code == 2
    assert draft.read_bytes() == original
    sheet = json.loads(original)
    assert [x["input"] for x in sheet["steps"]] == [1, 9, None]
    assert all(x["expected"] is None and x["status"] is None for x in sheet["steps"])
    compile_args = [*base, "--expectations", str(draft), "--export", str(output)]
    assert cli.invoke(app, compile_args).exit_code == 2 and not output.exists()
    sheet.update(
        result_table="entries",
        key_index=0,
        value_index=1,
        api_rows=["items"],
        api_key="ref",
        api_value="amount",
    )
    for row in sheet["steps"]:
        row["status"] = 200
    draft.write_text(json.dumps(sheet))
    assert cli.invoke(app, compile_args).exit_code == 2
    assert not output.exists() and not list((root / "records").rglob("form-plans/*.json"))
    for row, expected in zip(sheet["steps"], [2, 18, None], strict=True):
        row["expected"] = expected
    draft.write_text(json.dumps(sheet))
    compiled = cli.invoke(app, compile_args)
    assert compiled.exit_code == 0, compiled.output
    plan = FormSequence.model_validate_json(output.read_bytes())
    assert plan.version == 4 and [x.after for x in plan.steps] == [2, 18, None]
    assert json.loads(compiled.stdout)["execution"] == "NOT_RUN" and Fixture(root, key).matches()


def test_four_updates_same_record_then_delete(project):
    from testos_cli.main import app

    root, _, key = project
    profile = setup(project)
    result = CliRunner().invoke(
        app,
        [
            "form-plan",
            "--project",
            str(root),
            "--profile",
            profile,
            "--generate",
            "delete",
            "--updates",
            "4",
            "--page-rows",
            "entries:0:1",
            "--api-rows",
            "items:ref:amount",
            "--expected",
            "same",
        ],
    )
    assert result.exit_code == 0, result.output
    req = dict(root=str(root), ref=json.loads(result.stdout)["workflow"])
    preview = dispatch(root, dict(req, action="verify_preview"))
    run = dispatch(root, dict(req, action="verify_run", approved=preview["digest"]))
    verified = run["result"]
    assert verified["gate"] == "PASS" and verified["recovery"] == "RESTORED"
    assert len(verified["record_review"]) == 6 and Fixture(root, key).matches()
    for step in verified["record_review"]:
        assert step["before"] == step["after"] == dict(page="PASS", api="PASS", database="PASS")
