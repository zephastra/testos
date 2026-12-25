import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException
from testos_api import independent as review
from testos_api.deployment import deployment_status
from testos_contracts import AccessContext, PrincipalKind

CTX = AccessContext(
    tenant_id="t", principal_id="owner", principal_kind=PrincipalKind.HUMAN, roles={"owner"}
)


@pytest.fixture(autouse=True)
def audit_sink(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("testos_api.routes._record_audit", lambda *args: None)


def test_risk_opt_in_and_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    cfg = {"base_url": "https://model.invalid", "model": "unit"}
    monkeypatch.setattr(review, "provider_credentials", lambda _: (cfg, None))
    monkeypatch.setattr(review, "reserve_diagnosis", lambda *args: calls.append("reserve"))
    monkeypatch.setattr(
        review,
        "changed_files",
        lambda *args, **kwargs: [
            {"path": "internal.py", "patch": "@@ ...\n+if secret_amount >= 23456:"}
        ],
    )

    def generate(config: Any, key: Any, messages: Any) -> Any:
        calls.append("model")
        assert json.loads(messages[1]["content"]) == {"categories": ["amount", "boundary"]}
        assert "internal.py" not in str(messages) and "23456" not in str(messages)
        return '{"risks":[],"gaps":["check threshold"]}', {"model": "unit"}

    monkeypatch.setattr(review, "completion", generate)
    query = review.RiskInput.model_validate(
        {
            "comparison": {"base": "a" * 40, "head": "b" * 40, "repository": "org/code"},
            "path": "internal.py",
        }
    )
    preview = review.risks(query, CTX)
    assert calls == [] and preview["lines"]["amount"] == [2]
    query.approved_digest = preview["digest"]
    assert review.risks(query, CTX)["result"]["gaps"]
    assert calls == ["reserve", "model"]
    cfg["model"] = "other"
    with pytest.raises(HTTPException) as exc:
        review.risks(query, CTX)
    assert exc.value.status_code == 409
    assert len(calls) == 2


def test_independent_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    criterion = "Above 100, deduct 10"
    asset = SimpleNamespace(
        id="req",
        version=1,
        content={
            "confirmed": True,
            "id": "req",
            "title": "Discount",
            "description": "not shared",
            "source_ref": "private",
            "source_version": "1",
            "criteria": [{"id": "total", "description": criterion}],
        },
    )
    monkeypatch.setattr(review, "_list", lambda *args: [asset])
    monkeypatch.setattr(
        review, "provider_credentials", lambda _: ({"model": "m", "base_url": "url"}, None)
    )
    monkeypatch.setattr(review, "reserve_diagnosis", lambda *args: None)
    data = review.DraftInput.model_validate(
        {"criterion": {"id": "req", "version": 1, "criterion_id": "total"}}
    )
    preview = review.acceptance(data, CTX)
    assert preview["preview"] == {"criterion": criterion}
    data.approved_digest = preview["digest"]
    case = {
        "title": "Boundary",
        "steps": ["Pay 100"],
        "preconditions": "",
        "expected_result": "100",
        "basis": criterion,
    }
    monkeypatch.setattr(
        review,
        "completion",
        lambda *args: (json.dumps({"cases": [case], "gaps": []}), {"model": "m"}),
    )
    assert review.acceptance(data, CTX)["result"]["cases"] == [case]
    case["basis"] = "at least 100"
    with pytest.raises(HTTPException) as exc:
        review.acceptance(data, CTX)
    assert exc.value.status_code == 502
    asset.content["confirmed"] = False
    with pytest.raises(HTTPException) as exc:
        review.acceptance(data, CTX)
    assert exc.value.status_code == 409


def test_deployment_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    private = Ed25519PrivateKey.generate()

    def encode(data: bytes) -> str:
        return base64.b64encode(data).decode()

    monkeypatch.setenv(
        "TESTOS_DEPLOYMENT_PUBLIC_KEY", encode(private.public_key().public_bytes_raw())
    )
    monkeypatch.setenv("TESTOS_DEPLOYMENT_PROOFS", str(tmp_path))
    spec = {"target_url": "https://example.invalid/"}
    start = "2026-01-02T10:00:00Z"
    end = "2026-01-02T10:01:00Z"
    run = {
        "tenant_id": "t",
        "id": "r",
        "environment": "stage",
        "started_at": start,
        "finished_at": end,
    }
    execution = {"commit_sha": "a" * 40, "build_ref": "v1"}
    result = {"report": {"run": run}, "execution": execution}
    record = {
        **spec,
        **execution,
        "tenant_id": "t",
        "run_id": "r",
        "repository": "a/b",
        "environment": "stage",
        "observed_from": start,
        "observed_until": end,
    }

    def check() -> str:
        return deployment_status(result, spec, "a/b")

    path = tmp_path / (hashlib.sha256(b'["t","r"]').hexdigest() + ".json")
    assert check() == "MISSING"

    def write(**kw: str) -> None:
        payload = json.dumps({**record, **kw}).encode()
        sig = private.sign(b"testos-deployment-v1\0" + payload)
        path.write_text(json.dumps({"payload": encode(payload), "signature": encode(sig)}))

    write()
    assert check() == "VERIFIED"
    write(commit_sha="f" * 40)
    assert check() == "MISMATCH"
    write(observed_until=start)
    assert check() == "NO_INTERVAL"
    write(tenant_id="other")
    assert check() == "WRONG_SCOPE"
    path.write_text("{}")
    assert check() == "INVALID"


def test_runtime_supplement_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        review, "provider_credentials", lambda _: ({"model": "unit", "base_url": "url"}, None)
    )
    monkeypatch.setattr(review, "reserve_diagnosis", lambda *args: None)

    def reply(config: Any, key: Any, messages: Any) -> Any:
        assert json.loads(messages[1]["content"]) == {
            "requirement": "above 10",
            "surviving_comparisons": [">"],
        }
        return json.dumps(
            {
                "driver": "manual",
                "cases": [{"basis": "above 10", "check": "[10]", "expected": "false"}],
                "gaps": [],
            }
        ), {"model": "unit"}

    monkeypatch.setattr(review, "completion", reply)
    req = review.IntentInput(requirement="above 10", operators=[">"])
    req.approved_digest = review.plan_intent(req, CTX)["digest"]
    assert review.plan_intent(req, CTX)["result"]["cases"][0]["expected"] == "false"
    req.operators = ["<"]
    with pytest.raises(HTTPException) as exc:
        review.plan_intent(req, CTX)
    assert exc.value.status_code == 409
