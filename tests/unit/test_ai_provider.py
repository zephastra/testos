import json

import httpx
import pytest
from testos_ai.provider import ModelServiceError, completion


@pytest.mark.parametrize("host,thinking", [("api.deepseek.com", True), ("example.test", False)])
def test_connection_probe_uses_provider_specific_options(monkeypatch, host, thinking):
    real_client = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["max_tokens"] == 512
        assert ("thinking" in payload) == thinking
        if thinking:
            assert payload["thinking"] == {"type": "disabled"}
        payload = {"choices": [{"finish_reason": "stop", "message": {"content": '{"ok": true}'}}]}
        return httpx.Response(200, json=payload)

    def client(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("testos_ai.provider.httpx.Client", client)
    config = {"base_url": f"https://{host}", "model": "probe"}
    output, _ = completion(config, None, [{"role": "user", "content": "Return JSON"}], 512)
    assert json.loads(output) == {"ok": True}


def test_auth_error_uses_safe_message_without_echoing_vendor_body(monkeypatch):
    real_client = httpx.Client

    def client(**kwargs):
        mock = httpx.MockTransport(lambda _: httpx.Response(401, text="private vendor response"))
        return real_client(transport=mock, **kwargs)

    monkeypatch.setattr("testos_ai.provider.httpx.Client", client)
    with pytest.raises(ModelServiceError) as error:
        completion({"base_url": "https://example.test", "model": "probe"}, None, [], 512)
    assert error.value.upstream_status == 401
    assert "private vendor response" not in str(error.value)
