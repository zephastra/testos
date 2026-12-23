"""The model can choose a registered inspection or stop. Never a selector or effect."""

import json
from typing import Any
from urllib.parse import urlsplit

from .local_api import decode
from .project_scan import fingerprint
from .ui_vision import _request

Row = dict[str, Any]
INSTRUCTION = """Choose the next read-only inspection for a fictional text record.
The goal is to inspect both the new and existing form, once each, preferably new first.
A is the new form. B is the existing form. Select only from offered actions.
When an inspection is missing or unclear, stop. Reply with exactly one JSON object
{"action":"A"} or {"action":"B"} or {"action":"stop"}. Never request a write."""
TOOLS = {"A": "inspect_new", "B": "inspect_existing"}


def settings(model: Row | None) -> Row:
    if model is None:
        return dict(mode="offline", limit=0)
    base = model["url"].strip().rstrip("/")
    u = urlsplit(base)
    if not (
        u.hostname
        and model["model"]
        and not u.query
        and not u.fragment
        and u.username is None
        and (
            u.scheme == "https"
            or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))
        )
    ):
        raise ValueError("Expected a configured model")
    return dict(
        mode="model",
        limit=2,
        base=base,
        model=model["model"],
        revision=model.get("revision"),
        prompt=fingerprint(INSTRUCTION),
        send="Anonymous action IDs and text control types",
    )


def choose(
    available: list[str], seen: dict[str, list[str]], model: Row | None, log: list[Row]
) -> str:
    if (
        len(log) >= 2
        or len(log) != len(seen)
        or sorted([*available, *seen]) != sorted(TOOLS)
        or not available
        or any(
            not 1 <= len(tags) <= 6 or any(t not in ("input", "textarea") for t in tags)
            for tags in seen.values()
        )
    ):
        raise ValueError("Missing, untrusted or repeated action")
    data = dict(available=available, observed=seen)
    event: Row = dict(offered=available, observation=fingerprint(data), decision="stop")
    log.append(event)
    action = available[0]
    if model is not None:
        config = settings(model)
        body: Row = dict(
            model=config["model"],
            max_tokens=900,
            stream=False,
            response_format={"type": "json_object"},
            messages=[
                dict(role="system", content=INSTRUCTION),
                dict(role="user", content=json.dumps(data)),
            ],
        )
        if urlsplit(config["base"]).hostname == "api.deepseek.com":
            body["thinking"] = {"type": "disabled"}
        headers = {"Content-Type": "application/json"}
        if model["secret"]:
            headers["Authorization"] = "Bearer " + model["secret"]
        try:
            text = _request(config["base"], model, body, headers)
            reply = decode(text.encode("utf8"))
        except Exception:
            raise ValueError("No model decision") from None
        if set(reply) != {"action"} or reply["action"] not in available:
            raise ValueError("Stopped or invalid choice")
        action = reply["action"]
    event["decision"] = action
    return action
