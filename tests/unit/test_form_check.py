import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from testos_cli import form_check
from testos_cli.local_fixture import Fixture, create
from testos_contracts.form import FormPlan
from testos_kernel.form import evaluate, expected_rows

SOURCE = Path(__file__).resolve().parents[2] / "testing/form_example"
BASE = json.loads((SOURCE / "plan.json").read_text())


def test_history_diff_does_not_count_missing_or_skipped_checks_as_fixes():
    old = dict(id="original", evidence=dict(recovery="RESTORED"),
               result=dict(checks=dict.fromkeys(("a", "b", "c", "d", "e"), "BLOCK")))
    new = dict(evidence=dict(recovery="FAILED"), result=dict(checks={
        "a": "PASS", "b": "BLOCK", "c": "NOT_RUN", "d": "INCONCLUSIVE", "other": "BLOCK"
    }))
    assert form_check.comparison(old, new) == dict(
        original="original", original_recovery="RESTORED", recovery="FAILED",
        now_passing=["a"], still_blocked=["b"], newly_blocked=["other"],
        unconfirmed=["c", "d", "e"],
    )


@pytest.mark.parametrize(
    "edit",
    [
        dict(submit="https://example.invalid/x"),
        dict(page="//outside"),
        dict(page="/x?y"),
        dict(page="/../x"),
        dict(readback="/new"),
        dict(table="sqlite_schema"),
        dict(key="Score"),
        dict(fields={"token": 1}),
        dict(fields={"other": "free text"}),
        dict(fields={"n": True}),
        dict(fields={}),
        dict(fields={"n": 0.1}),
        dict(table="things;"),
        dict(url="http://127.0.0.1"),
        dict(expected_status=401),
        dict(after=None),
        dict(operation="update"),
        dict(operation="reject", expected_status=422),
        dict(source=""),
        dict(role=""),
        dict(before=2),
        dict(operation="update", before=7),
        dict(api_field=["secret"]),
    ],
)
def test_unsafe_or_ambiguous_plans(edit):
    with pytest.raises(ValueError):
        FormPlan.model_validate(dict(BASE, **edit))


def test_unique_key_and_precondition():
    plan = FormPlan.model_validate(BASE)
    assert expected_rows(plan, [(1, 2), (2, 3)]) == [(1, 2), (2, 3), (3, 7)]
    for pairs in ([(3, 5)], [(1, 2), (1, 3)]):
        with pytest.raises(ValueError):
            expected_rows(plan, pairs)


def test_readiness_business_cleanup_are_separate():
    first = dict(rows=0, total=0, keyed_sha="first")
    second = dict(rows=1, total=7, keyed_sha="second")
    scope = dict(plan=BASE, before=first, after=second)
    proof = dict(
        before=dict(database=first, ui=0, api=0, read_only=True),
        after=dict(database=second, ui=7, api=7, read_only=True),
        posts=1,
        response=201,
        recovery="RESTORED",
        gaps=[],
    )
    good = evaluate(scope, proof)
    assert good["gate"] == "PASS" and good["release"] == "UNDECIDED"
    for edits in (dict(recovery="FAILED"), dict(gaps=["unknown"]), dict(response=None)):
        assert evaluate(scope, dict(proof, **edits))["gate"] == "INCONCLUSIVE"
    assert evaluate(scope, dict(proof, posts=2))["gate"] == "BLOCK"
    proof["after"]["ui"] = True
    assert evaluate(scope, proof)["gate"] == "INCONCLUSIVE"
    proof["after"]["api"] = 5
    proof["recovery"] = "FAILED"
    assert evaluate(scope, proof)["gate"] == "BLOCK"
    proof["before"]["ui"] = 1
    assert not evaluate(scope, proof)["ready"]


@pytest.fixture
def trial(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "isolated"))
    monkeypatch.setattr(form_check, "browser_pin", lambda: ({"engine": "one"}, "test"))
    db = tmp_path / "seed.db"
    with closing(sqlite3.connect(db)) as conn:
        conn.executescript(
            "CREATE TABLE samples(id INTEGER,score INTEGER);INSERT INTO samples VALUES(1,2),(2,3);"
        )
    manifest = create(tmp_path, db, create(tmp_path, db, "")["digest"])
    adapter = tmp_path / "example.py"
    adapter.write_text("raise AssertionError('must not run')", encoding="utf8")
    return tmp_path, FormPlan.model_validate(BASE), adapter, manifest["fixture"]


def test_approval_covers_effects_and_is_single_use(trial, monkeypatch):
    root, plan, adapter, key = trial
    count = []
    monkeypatch.setattr(form_check, "run", lambda *args: count.append(1))
    approved = form_check.check(*trial, "")["approve"]
    assert not count
    with pytest.raises(ValueError):
        form_check.check(root, plan.model_copy(update={"role": "owner"}), adapter, key, approved)
    payload = adapter.read_bytes()
    adapter.write_text("pass")
    with pytest.raises(ValueError):
        form_check.check(*trial, approved)
    adapter.write_bytes(payload)
    with monkeypatch.context() as m:
        m.setattr(form_check, "browser_pin", lambda: ({"engine": "two"}, "test"))
        with pytest.raises(ValueError):
            form_check.check(*trial, approved)
    assert not count
    record = form_check.check(*trial, approved)
    assert record["result"]["gate"] == "INCONCLUSIVE"
    with pytest.raises(FileExistsError):
        form_check.check(*trial, approved)
    assert count == [1]
    with pytest.raises(ValueError):
        form_check.read_result(root, record["id"], "0" * 64)
    (Path(record["folder"]) / "report.json").write_text("{}")
    with pytest.raises(ValueError):
        form_check.read_result(root, record["id"], record["sha"])


def test_recovery_on_interruption_and_failed_restore(trial, monkeypatch):
    root, plan, adapter, key = trial
    copy = Fixture(root, key)

    def interrupted(*args):
        with closing(sqlite3.connect(copy.work)) as conn:
            conn.executescript("UPDATE samples SET score=11;")
        raise KeyboardInterrupt

    monkeypatch.setattr(form_check, "run", interrupted)

    def attempt():
        return form_check.check(*trial, form_check.check(*trial, "")["approve"])

    clean = attempt()
    assert clean["evidence"]["recovery"] == "RESTORED"
    assert copy.matches() and not copy.pending.exists()

    def fail(self):
        raise OSError("held copy")

    with monkeypatch.context() as m:
        m.setattr(Fixture, "restore", fail)
        dirty = attempt()
        assert dirty["evidence"]["recovery"] == "FAILED" and copy.pending.exists()
        assert dirty["result"]["gate"] == "INCONCLUSIVE"
        with pytest.raises(ValueError):
            form_check.check(*trial, "")
    preview = copy.recover("")
    assert copy.recover(preview["digest"])["status"] == "RESTORED"
    assert copy.matches() and not copy.pending.exists()


def test_missing_approval_evidence_denies_readback(trial, monkeypatch):
    monkeypatch.setattr(form_check, "run", lambda *args: None)
    report = form_check.check(*trial, form_check.check(*trial, "")["approve"])
    (Path(report["folder"]) / "approved.json").write_text("{}")
    with pytest.raises(ValueError):
        form_check.read_result(trial[0], report["id"], report["sha"])


def test_script_binding_and_legacy_approval_are_distinct(trial, monkeypatch):
    root, plan, adapter, key = trial
    script = root / "client.js"
    script.write_text("void 1;")
    calls = []
    monkeypatch.setattr(form_check, "run", lambda *args: calls.append(args[-1]))
    native = form_check.check(*trial, "")
    current = form_check.check(*trial, "", client_script=script)
    assert not calls
    assert "client_sha" not in native and native["scope"]["format"] == "local-form/1"
    assert current["scope"]["format"] == "local-form/2" and current["client_sha"]
    with pytest.raises(ValueError):
        form_check.check(*trial, native["approve"], client_script=script)
    with pytest.raises(ValueError):
        form_check.check(*trial, current["approve"])
    script.write_text("void 2;")
    with pytest.raises(ValueError):
        form_check.check(*trial, current["approve"], client_script=script)
    script.write_text("void 1;")
    outside = root / "child"
    outside.mkdir()
    (outside / "client.js").write_text("void 1;")
    for path in (outside / "client.js", adapter):
        with pytest.raises(ValueError):
            form_check.check(root, plan, adapter, key, "", client_script=path)
    assert not calls
    ran = form_check.check(*trial, current["approve"], client_script=script)
    assert calls == [b"void 1;"] and ran["result"]["gate"] == "INCONCLUSIVE"
    approved = Path(ran["folder"]) / "approved.json"
    pin = json.loads(approved.read_text())
    pin["client_sha"] = "0" * 64
    approved.write_text(json.dumps(pin))
    with pytest.raises(ValueError):
        form_check.read_result(root, ran["id"], ran["sha"])


@pytest.mark.parametrize(
    ("body", "ok"),
    [
        (b'{"note":"TestOSSample","score":7}', True),
        (b'{"note":"TestOSSample","score":7.0}', False),
        (b'{"score":true,"note":"TestOSSample"}', False),
        (b'{"score":7}', False),
    ],
)
def test_json_request_is_exact(body, ok):
    assert form_check.json_matches(FormPlan.model_validate(BASE), body) is ok


@pytest.mark.parametrize(
    "bad", [b'{"note":"TestOSSample","score":2,"score":7}', b"[]", b"{", b'{"score":NaN}', b"\xff"]
)
def test_json_decode_fails_closed(bad):
    with pytest.raises(ValueError):
        form_check.json_matches(FormPlan.model_validate(BASE), bad)


def test_dynamic_requires_request_observation():
    snapshot = dict(rows=2, total=5, keyed_sha="first")
    updated = dict(rows=3, total=12, keyed_sha="second")
    scope = dict(format="local-form/2", plan=BASE, before=snapshot, after=updated)
    proof = dict(
        before=dict(database=snapshot, ui=5, api=5, read_only=True),
        after=dict(database=updated, ui=12, api=12, read_only=True),
        posts=1,
        response=201,
        recovery="RESTORED",
        gaps=[],
        request="MATCH",
        attempts=1,
    )
    assert evaluate(scope, proof)["gate"] == "PASS"
    for key in ("request", "attempts", "after"):
        assert (
            evaluate(scope, {k: v for k, v in proof.items() if k != key})["gate"] == "INCONCLUSIVE"
        )
    assert evaluate(scope, dict(proof, attempts=True))["gate"] == "INCONCLUSIVE"
    assert evaluate(scope, dict(proof, attempts=2))["gate"] == "BLOCK"
    assert evaluate(scope, dict(proof, recovery="FAILED"))["gate"] == "INCONCLUSIVE"


def test_journey_scoping_and_reproducible_inputs():
    spec = json.loads((SOURCE / "journey.json").read_text())
    assert "journey" not in FormPlan.model_validate(BASE).model_dump()
    fields = {"note": "case-text", "contact": "case-email", "score": 7}
    plan = FormPlan.model_validate(dict(spec, fields=fields))
    values = plan.synthetic()
    assert values["contact"].endswith("@example.invalid")
    assert values["score"] == "7" and values["note"].isascii()
    assert FormPlan.model_validate(plan.model_dump()).synthetic() == values
    rule = spec["journey"]
    another = dict(spec, fields=fields, journey=dict(rule, sample="example_v2"))
    assert FormPlan.model_validate(another).synthetic()["note"] != values["note"]
    for edit in (
        dict(entry="/new"),
        dict(result="/summary"),
        dict(entry="//outside"),
        dict(form_link=rule["result_link"]),
        dict(sample="secret"),
    ):
        with pytest.raises(ValueError):
            FormPlan.model_validate(dict(spec, journey=dict(rule, **edit)))
    with pytest.raises(ValueError):
        FormPlan.model_validate(dict(BASE, fields=fields))


def test_journey_needs_both_visible_links_and_an_independent_metric():
    spec = json.loads((SOURCE / "journey.json").read_text())
    before = dict(rows=2, total=5, keyed_sha="a")
    after = dict(rows=3, total=12, keyed_sha="b")
    scope = dict(format="local-form/3", plan=spec, before=before, after=after)

    def state(db):
        return dict(
            ui=db["total"],
            api=db["total"],
            database=db,
            read_only=True,
            result_page=db["total"],
            ui_link=True,
            result_page_link=True,
        )

    proof = dict(
        before=state(before),
        after=state(after),
        posts=1,
        response=201,
        recovery="RESTORED",
        gaps=[],
    )
    assert evaluate(scope, proof)["gate"] == "PASS"
    for key in ("ui_link", "result_page_link", "result_page"):
        for phase in ("before", "after"):
            altered = dict(proof[phase])
            del altered[key]
            result = evaluate(scope, {**proof, phase: altered})
            assert result["gate"] == "INCONCLUSIVE"
            assert result["ready"] == (phase == "after")
    proof["after"]["result_page"] = 5
    result = evaluate(scope, proof)
    assert result["gate"] == "BLOCK" and result["checks"]["after.ui"] == "PASS"
