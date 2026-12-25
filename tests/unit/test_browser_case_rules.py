"""Contract, model boundary and independent acceptance, without browser dependencies."""

from typing import Any

import pytest
from testos_cli import browser_choice
from testos_cli.browser_binding import bind_controls
from testos_cli.browser_setup import edit_route, fill_plan, setup_paths
from testos_contracts.browser_case import (
    BrowserEntry,
    BrowserRule,
    BrowserSetup,
    BrowserSite,
    TextField,
    TextForm,
)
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


def test_setup_limits_public_input_and_route_inference():
    assert edit_route("/v1/4/edit/", 4) == "/v1/{id}/edit/"
    for path in ["/v1/4/4/edit", "/v1/44/edit"]:
        with pytest.raises(ValueError):
            edit_route(path, 4)
    with pytest.raises(ValueError):
        BrowserEntry(entry="/", role="editor", pages=["/unapproved"])
    spec = dict(
        source="review",
        role="editor",
        entry="/",
        pages=["/new", "/edit/4"],
        sample=4,
        table="items",
        key="number",
        columns=["heading"],
    )
    BrowserSetup(**spec)
    for changes in [
        dict(columns=["number"]),
        dict(columns=["heading", "HEADING"]),
        dict(captions=["Password"]),
        dict(entry="//host"),
        dict(pages=["/new", "/new"]),
        dict(pages=["/new", "/edit/4", "/drop/4"]),
        dict(pages=["/new", "/other?mode=1"]),
        dict(delete="/remove/{id}"),
        dict(fields={"x": "y"}),
    ]:
        with pytest.raises(ValueError):
            BrowserSetup(**(spec | changes))


def test_model_binding_needs_independent_evidence():
    # Different page order, opaque field names, and unrelated storage names.
    other = FIELD.model_copy(update={"name": "next", "tag": "textarea"})
    forms = {
        "create": FORM.model_copy(update={"controls": [FIELD, other]}),
        "update": FORM.model_copy(update={"controls": [other, FIELD]}),
    }
    controls = {"create": {"x": "item", "y": "next"}, "update": {"z": "next", "w": "item"}}
    chosen = dict(x="heading", y="details", z="details", w="heading")
    target = RULE.model_dump(exclude={"fields"})
    prior = dict(item=sha("One"), next=sha("Two"))
    sample = dict(heading="One", details="Two")
    rule = bind_controls(target, forms, controls, chosen, prior, sample)
    assert rule.fields == {"item": "heading", "next": "details"}
    assert rule.operations() == ["create", "update"]
    choice = dict(create="A", update="B", assignments=chosen)
    obs = dict(
        selection=choice,
        rule=rule.model_dump(),
        offer=dict(
            pages={
                "A": dict(controls=[dict(id="x"), dict(id="y", finding="label")]),
                "B": dict(controls=[dict(id="z"), dict(id="w")]),
            }
        ),
    )
    plan = fill_plan(obs, dict(choice, order=["y", "x", "w", "z"]))
    assert plan["order"] == dict(create=["next", "item"], update=["item", "next"])
    assert plan["findings"] == dict(create=["next"], update=[])
    for order in (["x", "x", "w", "z"], ["x", "y"], ["x", "y", "z", "w", "extra"]):
        with pytest.raises(ValueError):
            fill_plan(obs, dict(choice, order=order))
    for suggestion in (
        dict(x="details", y="heading", z="heading", w="details"),
        dict(chosen, x="details", y="heading"),
        dict(chosen, x="details"),
        dict(chosen, w="unknown"),
        dict(chosen, extra="details"),
        {"x": "heading"},
    ):
        with pytest.raises(ValueError):
            bind_controls(target, forms, controls, suggestion, prior, sample)
    with pytest.raises(ValueError):
        bind_controls(target, forms, controls, chosen, {}, sample)
    with pytest.raises(ValueError):
        bind_controls(
            target,
            forms,
            controls,
            chosen,
            dict.fromkeys(prior, sha("One")),
            dict.fromkeys(sample, "One"),
        )
    with pytest.raises(ValueError):
        bind_controls(dict(target, delete="/drop/{id}"), forms, controls, chosen, prior, sample)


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


def test_site_cannot_redirect_or_expand_the_approved_actions():
    base = dict(
        port=45001, fixture="b" * 32, role=RULE.role, detail="/view/{id}", listing=["title"]
    )
    site = BrowserSite.model_validate(base)
    site.validate_rule(RULE)
    for change in (
        dict(url="https://example.invalid"),
        dict(port=0),
        dict(login="//other"),
        dict(login="/view/2"),
        dict(detail=RULE.edit),
        dict(listing=["unknown"]),
        dict(learn_detail=True),
        dict(learn_detail=True, listing=[], detail=None),
        dict(csrf="extra"),
        dict(login=RULE.create),
        dict(role="other"),
    ):
        with pytest.raises(ValueError):
            BrowserSite.model_validate(base | change).validate_rule(RULE)
    login = BrowserSite.model_validate(dict(base, login="/login"))
    assert not login.session_ok({})
    assert not login.session_ok(dict(session=dict(get=200, post=302, cookie=1)))
    assert login.session_ok(dict(session=dict(get=200, post=302, cookie=True)))


def test_detail_learning_requires_explicit_non_overlapping_sample_read():
    site = dict(detail="/view/{id}", login=None)
    scope = dict(entry="/", pages=["/add", "/edit/7"], sample=7)
    old = ["/", "/add", "/edit/7"]
    assert setup_paths(dict(site=site, scope=scope)) == old
    site["learn_detail"] = True
    assert setup_paths(dict(site=site, scope=scope)) == [*old, "/view/7"]
    assert setup_paths(dict(site=site, scope=dict(entry="/", pages=[]))) == ["/"]
    for override in (dict(login="/view/7"), dict(detail="/edit/{id}")):
        with pytest.raises(ValueError, match="review_sample_detail"):
            setup_paths(dict(site=site | override, scope=scope))
