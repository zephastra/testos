import json
from typing import Any

import httpx
import pytest
from fastapi import HTTPException
from testos_api.impact import PullInput, github_headers, resolve_pull
from testos_cli.main import app
from testos_contracts import AccessContext, PrincipalKind
from typer.testing import CliRunner


def test_read_token_is_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TESTOS_GITHUB_READ_TOKENS", json.dumps({"t": {"org/shop": "fake_token"}}))
    user = AccessContext(
        tenant_id="t",
        principal_id="p",
        principal_kind=PrincipalKind.HUMAN,
        roles={"owner"},
        authentication_mode="local",
    )
    assert github_headers(user, "org/shop")["Authorization"] == "Bearer fake_token"
    assert "Authorization" not in github_headers(user, "org/shop2")
    assert "Authorization" not in github_headers(
        user.model_copy(update={"tenant_id": "other"}), "org/shop"
    )
    assert "Authorization" not in github_headers(None, "org/shop")
    with pytest.raises(HTTPException):
        github_headers(user.model_copy(update={"roles": frozenset({"viewer"})}), "org/shop")


def test_pull_uses_merge_base(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(repo: str, path: str, context: Any) -> Any:
        if path == "pulls/17":
            return {"base": {"sha": "b" * 40}, "head": {"sha": "c" * 40}}
        assert path == "compare/" + "b" * 40 + "..." + "c" * 40
        return {"merge_base_commit": {"sha": "a" * 40}}

    monkeypatch.setattr("testos_api.impact.github", read)
    pair = resolve_pull(PullInput(repository="org/shop", number=17), None)
    assert pair.base == "a" * 40 and pair.head == "c" * 40


@pytest.mark.parametrize(
    "gate,head,code",
    [("PASS", "a", 0), ("BLOCK", "a", 1), ("INCONCLUSIVE", "a", 2), ("PASS", "b", 2)],
)
def test_gate_pin(monkeypatch: pytest.MonkeyPatch, gate: str, head: str, code: int) -> None:
    monkeypatch.setenv("TESTOS_ACCESS_TOKEN", "temporary")
    monkeypatch.setenv("TESTOS_API_URL", "http://localhost:8000")

    def post(*args: Any, **kwargs: Any) -> httpx.Response:
        return httpx.Response(
            200,
            request=httpx.Request("POST", args[1]),
            json={"gate": gate, "repository": "org/shop", "pull_number": 17, "head": head * 40},
        )

    monkeypatch.setattr(httpx.Client, "post", post)
    result = CliRunner().invoke(app, ["impact-gate", "org/shop", "17", "a" * 40])
    assert result.exit_code == code
    assert "temporary" not in result.output
