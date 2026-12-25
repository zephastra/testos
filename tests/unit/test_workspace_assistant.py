import json

import pytest
from fastapi import HTTPException
from testos_api import ai_routes as api
from testos_contracts import AccessContext, PrincipalKind
from testos_kernel.assistant import parse_answer, prepare

REQUEST = {"question": "Why?", "language": "en", "facts": {"F1": "BLOCK"}, "history": []}
CONFIG = {"id": "a", "base_url": "https://example.invalid/v1", "model": "fixture", "revision": "1"}


@pytest.mark.parametrize(
    "bad",
    ["https://local.invalid/page", "token=private", "sk-000000000000", "密码:1234", "x" * 1201],
)
def test_agent_redaction(bad):
    with pytest.raises(ValueError):
        prepare({**REQUEST, "question": bad}, CONFIG, "test")


def test_bad_citation_and_scope():
    with pytest.raises(ValueError):
        parse_answer(json.dumps({"answer": "x", "next": "y", "sources": ["F2"]}), REQUEST)
    digest = prepare(REQUEST, CONFIG, "a")["digest"]
    assert digest != prepare(REQUEST, CONFIG, "b")["digest"]
    assert digest != prepare({**REQUEST, "facts": {}}, CONFIG, "a")["digest"]


def test_confirm_quota_and_binding(monkeypatch):
    events = []
    sent = []
    ctx = AccessContext(
        tenant_id="tenant", principal_id="person", principal_kind=PrincipalKind.HUMAN
    )
    rights = []
    monkeypatch.setattr(api, "_permission", lambda c, p: rights.append(p))
    config = CONFIG.copy()
    monkeypatch.setattr(api, "provider_credentials", lambda t: (config, "dummy"))
    monkeypatch.setattr(api, "reserve_diagnosis", lambda _, event: events.append(event))

    def model(_, key, messages):
        sent.append(messages)
        return json.dumps({"answer": "Check", "next": "Review", "sources": ["F1"]}), {}

    monkeypatch.setattr(api, "completion", model)
    preview = api.workspace_assistant(api.WorkspaceQuestion(payload=REQUEST), ctx)
    assert not events and not sent and rights == [api.Permission.SCENARIO_CREATE]
    body = api.WorkspaceQuestion(payload=REQUEST, digest=preview["digest"])
    config["revision"] = "2"
    with pytest.raises(HTTPException) as changed:
        api.workspace_assistant(body, ctx)
    assert changed.value.status_code == 409 and not events and not sent
    config["revision"] = "1"
    with pytest.raises(HTTPException) as denied:
        api.workspace_assistant(
            body, ctx.model_copy(update={"principal_kind": PrincipalKind.AGENT})
        )
    assert denied.value.status_code == 403 and not events
    assert api.workspace_assistant(body, ctx)["sources"] == ["F1"]
    assert len(sent) == len(events) == 1
    assert events[0].action == "ai.diagnosis_requested"
    assert "Why?" not in events[0].model_dump_json()

    def reject(*_):
        raise ValueError("budget")

    monkeypatch.setattr(api, "reserve_diagnosis", reject)
    with pytest.raises(HTTPException) as limited:
        api.workspace_assistant(body, ctx)
    assert limited.value.status_code == 429 and len(sent) == 1

def test_optional_assistant_suggestions_are_advisory_only():
    base = dict(answer="Read only", sources=[], next="Review")
    for action in ("draft", "preflight", "execute", "approve", None, ["draft"]):
        parsed = parse_answer(json.dumps(dict(base, suggestion=action)), REQUEST)
        expected = dict(base, suggestion=action) if action in ("draft", "preflight") else base
        assert parsed == expected
