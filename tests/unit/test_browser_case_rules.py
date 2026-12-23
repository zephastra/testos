"""Contract, model boundary and independent acceptance, without browser dependencies."""

from typing import Any

import pytest
from testos_cli import browser_choice
from testos_contracts.browser_case import BrowserRule, TextField, TextForm
from testos_contracts.form_shape import FieldShape
from testos_gui.browser_case import render
from testos_kernel.browser_case import evaluate, sha

RULE = BrowserRule(
    source="review",
    role="editor",
    entry="/",
    create="/draft",
    edit="/change/{id}",
    sample=8,
    table="notes",
    key="code",
    fields={"item": "title"},
)
FIELD = TextField(
    name="item", tag="input", shape=FieldShape(kind="text", required=True, low=9, high=10)
)
FORM = TextForm(index=0, controls=[FIELD], submitter="input")


@pytest.mark.parametrize(
    "change",
    [
        dict(edit="/change"),
        dict(edit="/{id}?param=1"),
        dict(role="api_key"),
        dict(delete="/change/{id}"),
        dict(sample=True),
        dict(fields={"token": "title"}),
        dict(create="/change/77"),
        dict(via=["/change/89"]),
        dict(via=["/menu", "/menu"]),
        dict(edit="/{id}/7", delete="/7/{id}"),
        dict(create="//other"),
        dict(table="notes; DELETE"),
        dict(fields={"item": "code"}),
        dict(fields={"item": "Title", "next": "title"}),
    ],
)
def test_invalid_contract(change):
    with pytest.raises(ValueError):
        BrowserRule.model_validate({**RULE.model_dump(), **change})


def test_compilation():
    assert len(FORM.values(RULE, "create")["item"]) == 10
    assert FORM.values(RULE, "create") != FORM.values(RULE, "update")
    with pytest.raises(ValueError):
        RULE.path("delete", 10)
    with pytest.raises(ValueError):
        FORM.values(RULE, "delete")
    source = render(RULE, dict(create=FORM, update=FORM))
    assert "/change" not in source and "delete" not in source
    assert FORM.values(RULE, "update")["item"] in source
    with pytest.raises(ValueError):
        TextField(name="item", tag="input", shape=FieldShape(kind="text", required=True, high=7))


@pytest.mark.parametrize(
    "reply",
    [
        '{"action":"B","approval":true}',
        '{"action":"delete"}',
        '{"action":"stop"}',
        '{"action":"A","action":"B"}',
        '{"action":"A"}',
        '{"action":null}',
        "bad",
    ],
)
def test_untrusted_choice_stops(monkeypatch, reply):
    def provider(base, model, body, headers):
        assert "secret" not in str(body)
        return reply

    monkeypatch.setattr(browser_choice, "_request", provider)
    history = [{}]
    with pytest.raises(ValueError):
        browser_choice.choose(
            ["B"],
            {"A": ["input"]},
            dict(url="https://example.invalid", model="mock", secret="secret"),
            history,
        )
    assert history[-1]["decision"] == "stop"
    with pytest.raises(ValueError):
        browser_choice.choose(["B"], {"A": ["input"]}, None, history)


def test_evidence_is_required():
    scope = dict(
        baseline=dict(count=1, sha=sha("baseline")),
        rule=RULE.model_dump(),
        forms={op: FORM.model_dump() for op in RULE.operations()},
    )
    evidence: dict[str, Any] = dict(
        steps=[],
        requests=[dict(method="GET", route=sha("/"), status=200)],
        before=scope["baseline"],
        recovery="RESTORED",
        gaps=[],
        unchanged=True,
    )
    for op in RULE.operations():
        values = FORM.values(RULE, op)
        evidence["steps"].append(
            dict(
                id=20,
                operation=op,
                body=sha(values),
                form=sha(FORM.model_dump()),
                count=2,
                status=303,
                others=sha("baseline"),
                target=sha(values),
                ui=True,
            )
        )
        route = sha(RULE.path(op, 20))
        evidence["requests"].extend(
            [
                dict(method="GET", route=route, status=200),
                dict(method="POST", route=route, status=303),
                dict(method="GET", route=sha("/"), status=200),
            ]
        )
    assert evaluate(scope, evidence)["gate"] == "PASS"
    for field in evidence:
        subset = {k: v for k, v in evidence.items() if k != field}
        assert evaluate(scope, subset)["gate"] != "PASS"
    step = evidence["steps"][1]
    for key, value in list(step.items()):
        del step[key]
        assert evaluate(scope, evidence)["gate"] != "PASS"
        step[key] = value
    step["others"] = sha("an unrelated record changed")
    assert evaluate(scope, evidence)["gate"] == "BLOCK"
