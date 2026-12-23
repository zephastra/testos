"""Local controls for reviewed labels, budget and invalid model outputs."""

import json

import pytest
from testos_cli import form_agent as agent
from testos_gui.captions import public_caption

MODEL = dict(url="https://provider.invalid", model="mock", secret="")


@pytest.mark.parametrize(
    "value",
    [
        "Name: 456",
        "api key",
        "OTP",
        "password",
        "验证码",
        "a@b.test",
        "Bearer 1",
        "Secret",
        "信用卡",
        "User\nName",
        "one/two",
        "A" * 25,
        None,
    ],
)
def test_no_private_or_unbounded_captions(value):
    assert not public_caption(value)


def trial():
    fields = {"c1": dict(id="c1", type="text", required=False)}
    return agent.Agent(
        fields,
        fields,
        {"c1": {"label": "Amount"}},
        b"",
        "any",
        dict(base=MODEL["url"], model="mock", limit=1),
        [],
    )


@pytest.mark.parametrize(
    "change,error",
    [
        ({"action": "unknown"}, "invalid_action"),
        ({"purpose": "MadeUp"}, "invalid_purpose"),
        ({"check": "approve"}, "invalid_check"),
        ({"verdict": "PASS"}, "invalid_keys"),
        ({"action": "stop"}, "invalid_stop"),
        ({"action": ["c1"]}, "invalid_action"),
    ],
)
def test_invalid_decisions_are_closed_and_sanitized(tmp_path, monkeypatch, change, error):
    a = trial()
    raw = dict(action="c1", purpose="amount", check="numeric")
    raw.update(change)
    monkeypatch.setattr(agent, "_request", lambda *_: json.dumps(raw))
    path = tmp_path / "turn.json"
    result = a.turn(path, [{"id": "c1"}], [], MODEL)
    assert set(result) == {"request", "error"} and result["error"] == error
    assert result == a.turn(path, [{"id": "c1"}], [])
    with pytest.raises(ValueError):
        a.turn(path, [{"id": "c1"}], [{"result": "PASS", "recovered": True}], MODEL)


def test_comparison_does_not_treat_skipped_or_unknown_as_success():
    labels = dict(
        source_sha="src", purposes={"c1": "amount", "c2": "name", "c3": "query"}, revision=1
    )
    draft = dict(
        sha="src",
        actions=[{"id": k} for k in labels["purposes"]],
        goal="forms",
        limit=3,
        agent=dict(ref="anonymous", focus="any", image=False),
        decisions={},
    )
    items = [
        dict(id=k, result="PASS", recovered=True, operated=True, trial=dict(purpose=v))
        for k, v in (("c1", "unknown"), ("c2", "quantity"))
    ]
    report = dict(id="a", model_decisions=2, history=items, reason="stopped")
    batches = [(draft, report), (draft, dict(report, id="b"))]
    scored = agent.compare(batches, labels)
    assert scored["rows"][0]["outcomes"] == dict(
        match=[], mismatch=["c2"], unknown=["c1"], unverified=["c3"]
    )
    assert scored["rows"][0]["denominator"] == 3 and scored["business_result"] == "INCONCLUSIVE"
    for bad in [
        dict(labels, source_sha="other"),
        dict(labels, purposes={"c4": "name"}),
        dict(labels, revision=True),
        dict(labels, purposes={"c1": "unknown"}),
    ]:
        with pytest.raises(ValueError):
            agent.compare(batches, bad)
    for other in [
        dict(draft, limit=1),
        dict(draft, agent=dict(draft["agent"], focus="amount")),
        dict(draft, agent=dict(draft["agent"], resume="previous")),
    ]:
        with pytest.raises(ValueError):
            agent.compare([(draft, report), (other, report)], labels)
