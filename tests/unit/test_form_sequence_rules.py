import copy
import json
from pathlib import Path

import pytest
from testos_cli import form_suggest
from testos_contracts.form import FormPlan, parse_form
from testos_kernel.form import evaluate

BASE = Path(__file__).resolve().parents[2] / "testing/form_example"
SPEC = json.loads((BASE / "sequence.json").read_bytes())
FORM = form_suggest.AnonymousForm(
    requirement="Update a value", controls=["number", "submit"], minimum=1, maximum=9
)
VALID = dict(purpose="create_update", initial=2, edited=3, expectation="sum", question="")


@pytest.mark.parametrize(
    "patch",
    [
        {"role": "other"},
        {"record": 1},
        {"table": "other"},
        {"source": "other"},
        {"before": 1},
        {"operation": "create"},
        {"readback": "/other"},
        {"metric": "rows"},
        {"journey": None},
    ],
)
def test_scope(patch):
    data = copy.deepcopy(SPEC)
    data["steps"][1].update(patch)
    with pytest.raises(ValueError):
        parse_form(data)


def test_delete_must_be_last_and_target_new_row():
    with pytest.raises(ValueError):
        FormPlan.model_validate(SPEC["steps"][-1])
    for data in (
        SPEC["steps"][::-1],
        SPEC["steps"][1:],
        SPEC["steps"] + SPEC["steps"][1:],
        SPEC["steps"][:2] + [dict(SPEC["steps"][-1], fields={"id": 1})],
    ):
        with pytest.raises(ValueError):
            parse_form(dict(version=2, steps=data))


@pytest.mark.parametrize(
    "change",
    [
        dict(approved=True),
        dict(initial=True),
        dict(initial=10),
        dict(edited=2),
        dict(purpose="delete"),
        dict(expectation="unknown"),
        dict(release="PASS"),
    ],
)
def test_untrusted_suggestions(change):
    with pytest.raises(ValueError):
        form_suggest.proposal(FORM, json.dumps({**VALID, **change}))


def test_request_bound_no_writes(monkeypatch):
    sent = []

    def ask(base, model, body, headers):
        sent.append(json.loads(body["messages"][1]["content"]))
        return json.dumps(VALID)

    monkeypatch.setattr(form_suggest, "_request", ask)
    model = dict(model="test", secret="", url="https://example.invalid")
    pin = form_suggest.suggest(FORM, model)["digest"]
    with pytest.raises(ValueError):
        form_suggest.suggest(FORM.model_copy(update={"maximum": 8}), model, pin)
    assert not sent
    reply = form_suggest.suggest(FORM, model, pin)
    assert sent == [FORM.model_dump()] and reply["execution"] == "NOT_RUN"
    assert reply["status"] == "DRAFT" and reply["release"] == "UNDECIDED"
    with pytest.raises(ValueError):
        form_suggest.AnonymousForm.model_validate({**FORM.model_dump(), "url": "extra"})


def test_incomplete_or_failed_cleanup_cannot_pass():
    scopes = []
    events = []
    for i, step in enumerate(SPEC["steps"]):
        item = {"posts": 1, "response": 200, "gaps": [], "submitted_image": "a" * 64}
        item["starting_image"] = "a" * 64
        bound = {"plan": step, "format": "local-form/3"}
        for phase, n in (("before", i), ("after", i + 1)):
            rows = (2, 3, 3, 2)[n]
            n = (5, 12, 9, 5)[n]
            db = {"total": n, "rows": rows, "keyed_sha": "a" * 64}
            bound[phase] = db
            item[phase] = dict(
                database=db,
                ui=n,
                api=n,
                result_page=n,
                ui_link=True,
                result_page_link=True,
                read_only=True,
            )
        events.append(item)
        scopes.append(bound)
    scope = dict(
        before=scopes[0]["before"],
        after=scopes[-1]["after"],
        format="local-form/4",
        plan=parse_form(SPEC).model_dump(),
        steps=scopes,
    )
    for s, step in zip(scopes, scope["plan"]["steps"], strict=True):
        s["plan"] = step
    evidence = dict(steps=events, gaps=[], recovery="FAILED")
    assert evaluate(scope, evidence)["gate"] == "INCONCLUSIVE"
    evidence.update(recovery="RESTORED")
    assert evaluate(scope, evidence)["gate"] == "PASS"
    events[-1]["starting_image"] = "b" * 64
    assert evaluate(scope, evidence)["gate"] == "INCONCLUSIVE"
    events[-1]["starting_image"] = "a" * 64
    del events[-1]["submitted_image"]
    assert evaluate(scope, evidence)["gate"] == "INCONCLUSIVE"
    del events[0]["after"]["ui"]
    with pytest.raises(ValueError):
        evaluate(scope, evidence)
