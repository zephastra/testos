"""Evidence preservation, stop behavior and recovery across real browser submissions."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from testos_cli.form_check import check, read_result
from testos_cli.local_fixture import Fixture, create
from testos_contracts.form import FormSequence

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
