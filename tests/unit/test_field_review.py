"""Untrusted field advice cannot approve execution, choose arbitrary data or issue a verdict."""

import json

import pytest
from testos_cli import field_advice
from testos_contracts.ui_state import FieldHint, FieldTrial
from testos_kernel.field_review import TRIALS, facts, findings, interpret
from testos_kernel.ui_explore import FORM

MODEL = dict(url="https://provider.invalid", model="mock", secret="fixture")
DRAFT = dict(sha="a" * 64, limit=2)
FIELDS = [dict(id="c1", type="text", required=True), dict(id="c2", type="number", required=False)]


def field(kind="text", **attrs):
    return interpret(
        dict(type=kind, id="c1", hint=dict(ordinal=3, required=True, **attrs), **attrs), None, False
    )


def test_length_fitting_requires_reviewed_non_structured_recipe():
    hint = FieldHint(ordinal=0, required=True, maximum_length=6, autocomplete="name")
    meta = dict(type="text", id="c1", autocomplete="name", hint=hint.model_dump())
    result = interpret(meta, None, False, fit=True)
    assert result["recipe"] == "fit.name" and len(result["sample"]) == 6
    assert "sample_gap" in interpret(meta, None, False)
    with pytest.raises(ValueError):
        FieldTrial(hint=hint, recipe="fit.email")


def test_recipes_depend_on_evidence_and_constraints():
    assert set(TRIALS) == FORM
    assert field()["purpose"] == "unknown"
    assert field(autocomplete="given-name")["sample"] == "Alex Doe"
    assert field(autocomplete="postal-code")["purpose"] == "postal_code"
    assert "sample_gap" in field(autocomplete="name", maximum_length=6)
    assert field("email", autocomplete="name")["basis"] == "conflict"
    assert field("search")["purpose"] == "query"
    assert interpret(FIELDS[0], "quantity", False)["purpose"] == "unknown"
    assert interpret(FIELDS[1], "description", True)["basis"] == "conflict"
    assert interpret(FIELDS[1], "amount", True)["purpose"] == "amount"
    assert interpret(FIELDS[1], "unknown", True)["basis"] == "ambiguous"
    with pytest.raises(ValueError):
        FieldTrial(hint=FieldHint(ordinal=0, required=True), recipe="custom")
    report = findings({"fields": [field()]}, [])
    assert report["fields"][0]["control_result"] == "NOT_RUN"
    assert report["business_result"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    "bad",
    [
        {"autocomplete": "current-password"},
        {"bounds": ["1", "20", "0"]},
        {"bounds": ["10", "2", "1"]},
        {"bounds": ["1", "2", "1\n"]},
        {"minimum_length": 20, "maximum_length": 3},
        {"required": 1},
        {"label": "private"},
        {"ordinal": True},
        {"value": "private"},
    ],
)
def test_reject_unreviewed_field_metadata(bad):
    with pytest.raises(ValueError):
        FieldHint.model_validate({"ordinal": 0, "required": True, **bad})


def test_old_maps_and_ambiguous_binding():
    actions = [dict(id="c1", page=0, ordinal=0, kind="text", required=True)]
    state = {"total": 1}
    run = {"nodes": [dict(page=0, state=state)]}
    assert facts(run, actions) == FIELDS[:1]
    state["field_hints_v1"] = [dict(ordinal=0, required=True)] * 2
    with pytest.raises(ValueError):
        facts(run, actions)


@pytest.mark.parametrize(
    "bad",
    [
        "{}",
        '{"c1":"query"}',
        '{"c1":"query","c1":"query","c2":"quantity"}',
        '{"c1":"query","c2":"quantity","approve":true}',
        '{"c1":"submit","c2":"amount"}',
        '{"c1":"query","c2":"PASS"}',
        '{"c1":"query","c2":{}}',
        "private error",
    ],
)
def test_model_failure_is_consumed_not_saved_or_retried(tmp_path, monkeypatch, bad):
    calls = []

    def request(*_):
        calls.append(1)
        return bad

    monkeypatch.setattr(field_advice, "_request", request)
    args = (tmp_path / "source", DRAFT, FIELDS, {}, MODEL)
    token = field_advice.advice(*args, "")["approval"]
    assert not calls
    result = field_advice.advice(*args, token)
    assert result["status"] == "UNAVAILABLE" and result["execution"] == "NOT_RUN"
    assert "approval" not in result and "review" not in result
    assert bad not in (tmp_path / result["attempt"] / "failure.json").read_text()
    with pytest.raises(FileExistsError):
        field_advice.advice(*args, token)
    assert calls == [1]


def test_review_pins_every_input(tmp_path, monkeypatch):
    calls = []

    def request(_base, _cfg, body, _headers):
        calls.append(json.loads(body["messages"][1]["content"]))
        return '{"c2":"amount"}'

    monkeypatch.setattr(field_advice, "_request", request)
    folder = tmp_path / "source"
    aliases = {"c2": "Unit price"}
    for bad in [
        {"c1": "password"},
        {"c2": "otp"},
        {"c1": "https://example.invalid"},
        {"c1": "name", "c3": "Postal code"},
    ]:
        with pytest.raises(ValueError):
            field_advice.advice(folder, DRAFT, FIELDS, bad, MODEL, "")
    draft = field_advice.advice(folder, DRAFT, FIELDS, aliases, MODEL, "")
    token = draft["approval"]
    for args in [
        (dict(DRAFT, limit=1), aliases, MODEL),
        (DRAFT, {"c2": "Quantity"}, MODEL),
        (DRAFT, aliases, dict(MODEL, url="https://another.invalid")),
    ]:
        with pytest.raises(ValueError):
            field_advice.advice(folder, args[0], FIELDS, args[1], args[2], token)
    assert not calls
    result = field_advice.advice(folder, DRAFT, FIELDS, aliases, MODEL, token)
    assert calls == [draft["send"]] == [[dict(FIELDS[1], label="Unit price")]]
    ref = result["review"]
    assert field_advice.analyze(folder, DRAFT, FIELDS, ref)["fields"][1]["purpose"] == "amount"
    with pytest.raises(ValueError):
        field_advice.analyze(folder, dict(DRAFT, limit=1), FIELDS, ref)
    for file in tmp_path.glob("fields-*/*.json"):
        assert "Unit price" not in file.read_text() and "fixture" not in file.read_text()


@pytest.mark.parametrize(
    ("kind", "category"),
    [
        ("provider_limit", "provider_limit"),
        ("provider_incomplete", "provider_incomplete"),
        ("provider_http", "provider_http"),
        ("invalid", "provider_response"),
        ("timeout", "provider_timeout"),
        ("io", "provider_transport"),
        ("json", "response_json"),
        ("scope", "response_schema"),
    ],
)
def test_field_error_categories_do_not_leak(tmp_path, monkeypatch, kind, category):
    from testos_cli import ui_explore
    from testos_cli.ui_vision import ProviderReplyError

    def reject(*_):
        if kind == "timeout":
            raise TimeoutError("private_detail")
        if kind == "io":
            raise OSError("private_detail")
        if kind == "json":
            return "private_detail"
        if kind == "scope":
            return '{"private_detail":"amount"}'
        raise ProviderReplyError(kind if kind != "invalid" else "private_detail", "private_detail")

    def scope(*args, **kwargs):
        return None, dict(DRAFT, field_review=field_advice.analyze(tmp_path, DRAFT, FIELDS, ""))

    monkeypatch.setattr(ui_explore, "scope", scope)
    monkeypatch.setattr(field_advice, "_request", reject)
    args = tmp_path / "source", "a" * 64, 2, MODEL, {}
    ticket = ui_explore.propose_fields(*args)["approval"]
    report = ui_explore.propose_fields(*args, ticket)
    failure = (tmp_path / report["attempt"] / "failure.json").read_text()
    assert json.loads(failure)["category"] == report["category"] == category
    assert "private_detail" not in str(report) + failure
    assert report["status"] == "UNAVAILABLE" and report["offline_review"]["unclear"] == 2
    assert report["execution"] == "NOT_RUN" and "approval" not in report
    with pytest.raises(FileExistsError):
        ui_explore.propose_fields(*args, ticket)
