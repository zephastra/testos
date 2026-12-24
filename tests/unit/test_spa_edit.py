"""One edit, multiple results and one read-only retest path. No network or credentials."""

import json
from types import SimpleNamespace

import pytest
from testos_cli.local_retest import write
from testos_cli.spa import Boundary, attempt, events, preview, verified_record
from testos_contracts.spa import Selection, SpaEdit
from testos_kernel.browser_case import sha
from testos_kernel.form import evaluate


@pytest.fixture()
def case():
    plan = SpaEdit(
        role="editor",
        page="/edit/8",
        endpoint="/rows/8",
        method="PUT",
        status=200,
        before={"name": "Old", "code": "Stable"},
        changes={"name": "New"},
        labels=["Item", "Code", "Apply"],
        submit="Apply",
        reads=["/rows/8"],
        assets="/static",
        projections={"history": (sha([]), sha(["New"]))},
    )
    choice = Selection(fields={"name": "f2"}, submit="b4")
    proof = {"name": "f2", "code": "f0"}
    obs = dict(offer=dict(buttons={"b4": "Apply", "b7": "Other"}), proof=proof)
    lab = SimpleNamespace(seed=sha("seed"), origin="http://127.0.0.1:1234", binding=sha("local"))
    scope = preview(lab, plan, obs, choice)
    ev = events()
    for i, key in enumerate(["before", "after"]):
        row = sha(plan.before if not i else plan.before | plan.changes)
        ev[key] = dict(
            ui=row, api=row, database=row, **{"db.history": plan.projections["history"][i]}
        )
    request = dict(method="PUT", route=sha(plan.endpoint))
    visits = [dict(method="GET", route=sha(p)) for p in (plan.page, plan.endpoint)]
    ev.update(
        requests=[*visits, request, *visits],
        writes=[dict(request, status=200, body=sha(plan.changes))],
        selection=sha(scope["choice"]),
        restored=lab.seed,
        recovery="RESTORED",
    )
    return lab, plan, scope, ev


def test_recovery_record_must_match_unmodified_pending_evidence(case, tmp_path):
    _, _, scope, ev = case
    write(tmp_path / "scope.json", scope)
    ticket = attempt(scope, sha("local"))
    grant = dict(ticket=ticket, approval=sha(ticket))
    for name in ("edit", "pending"):
        write(tmp_path / f"{name}-approved.json", grant)
    prior = {k: v for k, v in ev.items() if k not in ("recovery", "restored")}
    pending = dict(ticket=ticket, evidence=prior, result=evaluate(scope, prior), draft=sha("draft"))
    record = dict(ticket=ticket, evidence=ev, result=evaluate(scope, ev), pending=sha(pending))
    path = tmp_path / "edit.json"
    write(path, record)
    with pytest.raises(FileNotFoundError):
        verified_record(path, sha(record))
    write(tmp_path / "pending.json", pending)
    assert verified_record(path, sha(record))["result"]["gate"] == "PASS"
    record["evidence"]["gaps"].append("changed")
    record["result"] = evaluate(scope, record["evidence"])
    path.write_text(json.dumps(record), encoding="utf8")
    with pytest.raises(ValueError, match="original edit"):
        verified_record(path, sha(record))


def test_wrong_mapping_and_button_cannot_authorize_writes(case):
    lab, plan, scope, _ = case
    for cols, button in [({"code": "f0"}, "b4"), ({"name": "f0"}, "b4"), ({"name": "f2"}, "b7")]:
        with pytest.raises(ValueError):
            preview(lab, plan, scope["observation"], Selection(fields=cols, submit=button))


def test_independent_history_can_block_a_successful_edit(case):
    _, _, scope, ev = case
    assert evaluate(scope, ev)["gate"] == "PASS"
    ev["after"]["db.history"] = sha([])
    result = evaluate(scope, ev)
    assert result["checks"]["after.ui"] == result["checks"]["request"] == "PASS"
    assert result["gate"] == "BLOCK"
    assert result["release"] == "UNDECIDED"


@pytest.mark.parametrize(
    "missing",
    [
        "recovery",
        "restored",
        "requests",
        "after",
        "before",
        "selection",
        "denied",
        "gaps",
        "writes",
    ],
)
def test_missing_evidence_never_passes(case, missing):
    _, _, scope, ev = case
    del ev[missing]
    assert evaluate(scope, ev)["gate"] == "INCONCLUSIVE"


def test_old_page_never_proves_new_result(case):
    _, _, scope, ev = case
    ev["requests"].append(ev["requests"].pop(2))
    assert evaluate(scope, ev)["checks"]["trace"] == "INCONCLUSIVE"


def test_single_request_and_body_boundary(case):
    lab, plan, _, _ = case

    def send(boundary, path, body):
        req = SimpleNamespace(
            method="PUT",
            url=lab.origin + path,
            redirected_from=None,
            headers={"content-type": "application/json"},
            post_data_buffer=body,
        )
        actions = []
        route = SimpleNamespace(
            request=req,
            fetch=lambda **kw: SimpleNamespace(status=200),
            fulfill=lambda **kw: actions.append("forward"),
            abort=lambda: actions.append("abort"),
        )
        boundary.handle(route)
        return actions

    allowed = b'{"name":"New"}'
    for path, body in [
        ("/rows/9", allowed),
        ("/rows/8?x=1", allowed),
        ("/rows/8", b'{"name":"New","code":0}'),
        ("/rows/8", b'{"name":"Old","name":"New"}'),
    ]:
        bound = Boundary(lab.origin, plan, events())
        bound.arm()
        assert send(bound, path, body) == ["abort"]
        assert not bound.events["writes"]
    bound = Boundary(lab.origin, plan, events())
    bound.arm()
    assert send(bound, plan.endpoint, allowed) == ["forward"]
    assert send(bound, plan.endpoint, allowed) == ["abort"]
    assert len(bound.events["writes"]) == 1


def test_tampered_retest_or_missing_parent_cannot_be_rechecked(case, tmp_path, monkeypatch):
    _, _, scope, ev = case
    write(tmp_path / "scope.json", scope)

    def save(name, evidence, parent):
        ticket = attempt(scope, sha(name), parent)
        record = dict(ticket=ticket, evidence=evidence, result=evaluate(scope, evidence))
        path = tmp_path / f"{name}.json"
        write(path, record)
        write(tmp_path / f"{name}-approved.json", dict(ticket=ticket, approval=sha(ticket)))
        return path, sha(record)

    failed = ev | {"after": ev["after"] | {"db.history": sha([])}}
    first, ref = save("first", failed, "")
    second, pin = save("second", ev, ref)
    assert verified_record(second, pin, first)["result"]["gate"] == "PASS"
    monkeypatch.chdir(tmp_path)
    assert (
        verified_record(second.relative_to(tmp_path), pin, first.relative_to(tmp_path))["result"][
            "gate"
        ]
        == "PASS"
    )
    with pytest.raises(ValueError):
        verified_record(second, pin)
    with pytest.raises(ValueError):
        verified_record(second, ref, first)
    first.write_text("{}", encoding="utf-8")
    with pytest.raises((ValueError, KeyError)):
        verified_record(second, pin, first)
