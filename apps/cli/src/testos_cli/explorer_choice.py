"""Only anonymous, enumerated control choices cross the model boundary."""

import json
import re
from typing import Any
from urllib.parse import urlsplit

from testos_kernel.ui_explore import GOALS

from .browser_choice import settings
from .local_api import decode
from .project_scan import fingerprint
from .ui_vision import _request

Row = dict[str, Any]
INSTRUCTION = """Select one next reversible check for a fictional application.
Use only an offered action ID. Prefer a required control, then a type not yet checked.
If no action fits the goal, or a previous check was unsuccessful, stop.
Return only JSON with one key "action" containing an offered ID or "stop"."""
OBJECTIVES = {
    "forms": "Check editable form inputs.",
    "navigation": "Check navigation gestures such as switching tabs, scrolling or hovering.",
    "mixed": "Check a variety of input and navigation controls.",
    "attachments": "Check a synthetic text attachment picker.",
}


def config(model: Row | None, limit: int) -> Row:
    if model is None:
        return dict(mode="offline", limit=0)
    if limit > 6:
        raise ValueError("Review up to six model decisions at a time")
    return dict(
        settings(model),
        limit=limit,
        prompt=fingerprint([INSTRUCTION, OBJECTIVES]),
        send="Fixed goal, anonymous action IDs, control types, required flags and check states",
    )


def public(action: Row) -> Row:
    key, kind, required = action["id"], action["kind"], action["required"]
    if (
        not isinstance(key, str)
        or not re.fullmatch("c[1-9][0-9]{0,3}", key)
        or (kind not in GOALS["mixed"] | GOALS["attachments"] or type(required) is not bool)
    ):
        raise ValueError("Unexpected control")
    return dict(id=key, type=kind, required=required)


def decide(goal: str, offered: list[Row], history: list[Row], model: Row | None) -> str:
    if goal not in GOALS or len(offered) > 10 or len(history) >= 120:
        raise ValueError("Invalid decision window")
    if not offered or any(a["result"] != "PASS" for a in history):
        return "stop"
    ids = [a["id"] for a in offered + history]
    if len(ids) != len(set(ids)) or any(a["kind"] not in GOALS[goal] for a in offered + history):
        raise ValueError("Outside the approved window")
    data = dict(
        goal=OBJECTIVES[goal],
        available=[public(a) for a in offered],
        checked=[dict(public(a), state="restored") for a in history],
    )
    if model is None:
        return str(offered[0]["id"])
    cfg = config(model, len(history) + 1)
    body: Row = dict(
        model=cfg["model"],
        max_tokens=900,
        stream=False,
        response_format={"type": "json_object"},
        messages=[
            dict(role="system", content=INSTRUCTION),
            dict(role="user", content=json.dumps(data)),
        ],
    )
    if urlsplit(cfg["base"]).hostname == "api.deepseek.com":
        body["thinking"] = {"type": "disabled"}
    headers = {"Content-Type": "application/json"}
    if model["secret"]:
        headers["Authorization"] = "Bearer " + model["secret"]
    try:
        reply = decode(_request(cfg["base"], model, body, headers).encode("utf8"))
    except Exception:
        raise ValueError("Decision unavailable") from None
    if set(reply) != {"action"} or reply["action"] not in ["stop", *[a["id"] for a in offered]]:
        raise ValueError("Invalid decision")
    return str(reply["action"])
