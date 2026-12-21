"""Anonymous intent, public controls and independent sequence constraints."""

import json

import pytest
from testos_cli import form_suggest as ai
from testos_cli.form_planner import compile_steps
from testos_cli.ui_map import reversible
from testos_cli.ui_vision import ProviderReplyError
from testos_contracts.form import parse_form
from testos_contracts.form_shape import Binding, FieldShape, FormShape, Move

FORM = ai.AnonymousForm(
    requirement="Create two records", minimum=-2, maximum=4, controls=["number", "submit"]
)
A = {"operation": "create", "slot": 1, "value": 0}
B = {"operation": "create", "slot": 2, "value": -2}
C = {"operation": "update", "slot": 1, "value": 4}
D = {"operation": "delete", "slot": 1}


def test_multi_intent_clarification_and_revised_draft():
    unclear = dict(actions=[A, B, C], expectation="unknown", question="What should be checked?")
    first = ai.proposal(FORM, json.dumps(unclear))
    assert first["status"] == "CLARIFY" and first["execution"] == "NOT_RUN"
    result = ai.proposal(FORM, json.dumps(dict(unclear, expectation="sum", question="")))
    assert result["status"] == "DRAFT" and result["proposal"]["purpose"] == "sequence"
    assert result["proposal"]["actions"] == [A, B, C] and result["release"] == "UNDECIDED"


@pytest.mark.parametrize(
    ("actions", "reason"),
    [
        ([B], "record_order"),
        ([C], "record_state"),
        ([A, dict(C, value=0)], "record_state"),
        ([A, D], "response_schema"),
        ([dict(A, value=True)], "response_schema"),
        ([dict(A, value=-3)], "sample_bounds"),
        ([dict(A, authorized=True)], "response_schema"),
        ([A] * 7, "response_schema"),
        ([], "missing_question"),
    ],
)
def test_unsafe_or_unusable_intent(actions, reason):
    with pytest.raises(ai.AdviceError, match=reason):
        ai.proposal(FORM, json.dumps(dict(actions=actions, expectation="count", question="")))


def test_bad_reply_not_retried_or_echoed(monkeypatch):
    model = dict(model="fixture", url="https://example.invalid", secret="")
    attempts = []

    def service(*_):
        attempts.append(1)
        raise ProviderReplyError("provider_limit", "untrusted")

    monkeypatch.setattr(ai, "_request", service)
    with pytest.raises(ai.AdviceError) as bad:
        ai.suggest(FORM, model, ai.suggest(FORM, model)["digest"])
    assert str(bad.value) == "provider_limit" and len(attempts) == 1
    with pytest.raises(ai.AdviceError, match="response_json"):
        ai.proposal(FORM, '{"actions":[],"actions":[0]}')


def test_public_constraints_and_reversible_selection():
    step = FieldShape(kind="number", required=True, low=-5, high=6, step=3)
    assert step.boundaries() == [-5, -2, 1, 4]
    assert not step.accepts(6) and not step.accepts(True)
    with pytest.raises(ValueError):
        FieldShape(kind="email", required=True, high=10).sample_length()
    with pytest.raises(ValueError):
        FieldShape(kind="select", required=True, options=[1, 1])
    with pytest.raises(ValueError):
        FormShape(form_id="entry", submit="/create", output_id="sum", fields={"token": step})
    check = dict(kind="date", path="/x", expect="restore", repeat=1)
    allowed = [dict(check, kind=k) for k in ("date", "radio", "time", "email")]
    raw = allowed + [dict(check, repeat=2), dict(check, kind="submit"), dict(check, path="/other")]
    assert reversible({"candidates": [json.dumps(c) for c in raw]}, "/x") == allowed


def profile():
    rule = Binding(
        source="policy_v2",
        role="member",
        entry="/start",
        result="/report",
        readback="/totals",
        api_field=["meta", "count"],
        metric="rows",
        table="entries",
        key="seq",
        column="amount",
        pages={"create": "/push", "update": "/edit", "delete": "/drop"},
    )
    forms = {}
    for op in rule.pages:
        fields = {"seq": FieldShape(kind="number", required=True)}
        if op != "delete":
            fields.update(
                amount=FieldShape(kind="select", required=True, options=[-2, 0, 4]),
                title=FieldShape(kind="text", required=True, low=2, high=5),
                contact=FieldShape(kind="email", required=True, low=35, high=36),
            )
        forms[op] = FormShape(
            form_id="table", submit="/apply/" + op, output_id="counter", fields=fields
        ).model_dump()
    return dict(
        scope={"rule": rule.model_dump()},
        first=55,
        forms=forms,
        links={**{op: op for op in rule.pages}, "result": "status"},
        output="volume",
    )


def test_deterministic_shape_data_and_version_lock():
    moves = [Move(**m) for m in (A, B, C, D)]
    first = compile_steps(profile(), moves)
    assert parse_form(first.model_dump()) == first == compile_steps(profile(), moves)
    assert [s.record for s in first.steps] == [55, 56, 55, 55]
    samples = first.steps[0].synthetic()
    assert len(samples["title"]) == 5 and len(samples["contact"]) == 35
    assert samples["contact"].endswith("@example.invalid")
    with pytest.raises(ValueError):
        parse_form(dict(first.model_dump(), controls=[]))
    with pytest.raises(ValueError):
        parse_form(dict(first.model_dump(), version=2))


@pytest.mark.parametrize(
    "steps",
    [
        [B],
        [C],
        [A, A],
        [A, D],
        [A, C, D, C],
        [A, C, D, A],
        [dict(A, value=1)],
        [dict(A, slot=6)],
        [A, B, dict(C, slot=3)],
    ],
)
def test_reject_new_or_retired_record_misuse(steps):
    with pytest.raises(ValueError):
        compile_steps(profile(), [Move(**m) for m in steps])
