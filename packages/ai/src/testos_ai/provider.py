import json
from typing import Any
from urllib.parse import urlsplit

import httpx


class ModelServiceError(ValueError):
    def __init__(self, code: str, message: str, upstream_status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.upstream_status = upstream_status


def _http_error(status: int) -> ModelServiceError:
    reasons = {
        400: "请求参数被模型服务拒绝，请核对模型 ID 和 JSON 输出支持。",
        401: "模型服务未接受密钥，请检查当前连接保存的密钥。",
        402: "模型服务账户余额或额度不足。",
        403: "此密钥或账户没有调用该模型的权限。",
        404: "模型服务未找到请求的接口或模型，请核对基础地址和模型 ID。",
        429: "模型服务限制了请求频率或额度，请稍后再试或检查配额。",
    }
    return ModelServiceError(
        "upstream_http",
        reasons.get(status, "模型服务暂时不可用，请检查供应商状态和接口地址。"),
        status,
    )


def completion(
    configuration: dict[str, Any],
    key: str | None,
    messages: list[dict[str, str]],
    max_tokens: int | None = None,
) -> tuple[str, dict[str, Any]]:
    if len(json.dumps(messages, ensure_ascii=False)) > 50000:
        raise ValueError("模型输入超过 50000 字符的预算")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    payload = {
        "model": configuration["model"],
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens or configuration["max_output_tokens"],
        "response_format": {"type": "json_object"},
    }
    host = urlsplit(configuration["base_url"]).hostname
    if max_tokens is not None and host == "api.deepseek.com":
        # The connection test checks structured output without spending tokens on reasoning.
        payload["thinking"] = {"type": "disabled"}
    # No implicit retries: one requested generation is one billable attempt.
    with httpx.Client(timeout=75, trust_env=False, follow_redirects=False) as c:
        with c.stream(
            "POST",
            configuration["base_url"].rstrip("/") + "/chat/completions",
            headers=headers,
            json=payload,
        ) as r:
            if r.status_code != 200:
                raise _http_error(r.status_code)
            raw = bytearray()
            for chunk in r.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 1_000_000:
                    raise ValueError("模型响应超出大小上限")
    try:
        response = json.loads(raw)
        choice = response["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ModelServiceError("output_truncated", "模型耗尽输出额度，未能返回完整 JSON。")
        content = choice["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ModelServiceError("empty_output", "模型没有返回可读的 JSON 内容。")
        return content, {
            "model": response.get("model", configuration["model"]),
            "usage": response.get("usage"),
            "calls": 1,
        }
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ModelServiceError("invalid_response", "模型响应不符合兼容 OpenAI 的协议。") from exc
