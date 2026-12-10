import json
from typing import Any

import httpx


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
    # No implicit retries: one requested generation is one billable attempt.
    with httpx.Client(timeout=75, trust_env=False, follow_redirects=False) as c:
        with c.stream(
            "POST",
            configuration["base_url"].rstrip("/") + "/chat/completions",
            headers=headers,
            json=payload,
        ) as r:
            if r.status_code != 200:
                raise ValueError(
                    f"模型服务返回 HTTP {r.status_code}；请检查地址、模型、密钥及 JSON 输出支持"
                )
            raw = bytearray()
            for chunk in r.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 1_000_000:
                    raise ValueError("模型响应超出大小上限")
    try:
        response = json.loads(raw)
        choice = response["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("模型输出被截断，请缩小测试范围")
        content = choice["message"]["content"]
        if not isinstance(content, str):
            raise ValueError("模型未返回文本 JSON")
        return content, {
            "model": response.get("model", configuration["model"]),
            "usage": response.get("usage"),
            "calls": 1,
        }
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("模型响应不符合兼容 OpenAI 的协议") from exc
