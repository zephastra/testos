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


def record_rule():
    from testos_contracts.form import RecordExpectations

    return RecordExpectations.model_validate(
        dict(
            source="policy_v2",
            revision=3,
            role="member",
            table="entries",
            key="seq",
            column="amount",
            result_table="ledger",
            key_index=1,
            value_index=0,
            api_rows=["nested", "values"],
            api_key="row",
            api_value="cost",
            steps=[
                dict(
                    operation=m["operation"],
                    slot=m["slot"],
                    input=m.get("value"),
                    expected=expected,
                    status=status,
                )
                for m, expected, status in zip(
                    (A, B, C, D), (10, 0, 40, None), (201, 201, 200, 204), strict=True
                )
            ],
        )
    )


def test_record_rules_link_each_action_and_preserve_legacy_bytes():
    from testos_cli.project_scan import fingerprint

    moves = [Move(**m) for m in (A, B, C, D)]
    old = compile_steps(profile(), moves).model_dump()
    assert "expectations" not in old and parse_form(old).model_dump() == old
    rule = record_rule()
    plan = compile_steps(profile(), moves, rule)
    assert parse_form(plan.model_dump()) == plan
    assert rule.binding(1) == dict(slot=2, revision=3, rule_sha=fingerprint(rule.model_dump()))
    assert [step.after for step in plan.steps] == [10, 0, 40, None]
    assert [step.before for step in plan.steps] == [None, None, 10, 40]
    assert [step.expected_status for step in plan.steps] == [201, 201, 200, 204]
    assert plan.steps[0].fields["amount"] == 0
    with pytest.raises(ValueError):
        compile_steps(profile(), moves[:-1], rule)
    with pytest.raises(ValueError):
        compile_steps(profile(), [Move(**dict(A, value=-2)), *moves[1:]], rule)
    for key, value in (("version", 3), ("expectations", None), ("controls", None)):
        with pytest.raises(ValueError):
            parse_form(dict(plan.model_dump(), **{key: value}))
    for key, value in (
        ("role", "owner"),
        ("revision", 0),
        ("key", "alt"),
        ("table", "moved"),
        ("source", "other"),
        ("api_key", "cost"),
        ("api_rows", ["secret"]),
        ("result_table", "table#other"),
        ("value_index", 1),
        ("api_value", "token"),
        ("column", "credit"),
        ("extra", "unexpected"),
    ):
        data = plan.model_dump()
        data["expectations"][key] = value
        with pytest.raises(ValueError):
            parse_form(data)
    for key, value in (
        ("expected", 1),
        ("input", True),
        ("slot", 2),
        ("status", 200),
        ("operation", "delete"),
    ):
        data = plan.model_dump()
        data["expectations"]["steps"][0][key] = value
        with pytest.raises(ValueError):
            parse_form(data)


def test_record_readback_never_coerces_or_exports_rows():
    from testos_cli.form_check import api_pairs, record_proof
    from testos_cli.project_scan import fingerprint

    rule = record_rule()
    rows = [dict(row=3, cost=-4), dict(row=1, cost=0)]

    def proof(items):
        return record_proof(api_pairs({"nested": {"values": items}}, rule), 1)

    assert (
        proof(rows)
        == proof(rows[::-1])
        == dict(
            rows=2,
            keyed_sha=fingerprint([(1, 0), (3, -4)]),
            present=True,
            target_sha=fingerprint(0),
        )
    )
    for bad in (
        rows * 2,
        [dict(row=True, cost=1)],
        [dict(row=1, cost=False)],
        [dict(row=1, cost="3")],
        [{"row": 1}],
        [None],
        {},
        None,
        [dict(row=i, cost=1) for i in range(257)],
    ):
        with pytest.raises((ValueError, KeyError)):
            proof(bad)


def test_auto_plan_observed_limits_and_separate_review():
    from testos_cli.form_generate import review, samples

    item = profile()
    assert len(samples(item, "create", 1)) == 1
    moves = samples(item, "delete", 2)
    assert [m.value for m in moves] == [-2, 4, 4, -2, None, None]
    proposal, rule = review(item, moves, "", "", "", 1)
    assert rule is None and len(proposal["questions"]) == 3 and "workflow" not in proposal
    _, rule = review(item, moves, "same", "grid:2:0", "data.groups:identifier:value", 2)
    plan = compile_steps(item, moves, rule)
    assert plan.version == 4 and plan.expectations.api_rows == ["data", "groups"]
    assert [step.record for step in plan.steps] == [55, 56, 55, 56, 55, 56]
    assert [step.before for step in plan.steps] == [None, None, -2, 4, 4, -2]
    _, rule = review(item, moves, "10,20,11,0", "grid:0:1", "group:row:available", 3)
    assert compile_steps(item, moves, rule).steps[3].after == 0
    for last, count in (("remove", 1), ("create", 0), ("update", 3), ("delete", True)):
        with pytest.raises(ValueError):
            samples(item, last, count)
    for value, table, api in (
        ("1,2", "grid:1:2", "list:key:value"),
        ("same", "grid:0:0", "list:key:value"),
        ("same", "grid:-1:0", "list:key:value"),
        ("same", "grid:0:1", "list:key:token"),
        ("same", "grid:0:1", "/api:list:value"),
    ):
        with pytest.raises(ValueError):
            review(item, moves, value, table, api, 1)
    for op in ("create", "update"):
        item["forms"][op]["fields"]["amount"].update(options=[0])
    with pytest.raises(ValueError):
        samples(item, "update", 1)
    item = profile()
    item["scope"]["rule"]["pages"].pop("delete")
    with pytest.raises(ValueError, match="Unregistered"):
        samples(item, "delete", 1)


def test_repeated_updates_alternate_and_never_exceed_approved_limits():
    from testos_cli.form_generate import samples

    item = profile()
    moves = samples(item, "delete", 1, updates=4)
    assert [m.value for m in moves] == [-2, 4, -2, 4, -2, None]
    for count in (True, 0, 5, 1.5):
        with pytest.raises(ValueError):
            samples(item, "update", 1, updates=count)
    with pytest.raises(ValueError):
        samples(item, "delete", 2, updates=2)
    item["forms"]["update"]["fields"]["amount"]["options"] = [-2]
    start, update = samples(item, "update", 1)
    assert start.value != update.value == -2
    with pytest.raises(ValueError):
        samples(item, "update", 1, updates=2)


def test_auto_stepped_data_uses_only_legal_values():
    from testos_cli.form_generate import samples

    item = profile()
    for op in ("create", "update"):
        item["forms"][op]["fields"]["amount"] = FieldShape(
            kind="number", low=-5, high=11, step=3, required=True
        ).model_dump()
    moves = samples(item, "update", 1)
    assert [m.value for m in moves] == [-5, 10]
    item["forms"]["create"]["fields"]["seq"]["high"] = 54
    with pytest.raises(ValueError):
        samples(item, "create", 1)
