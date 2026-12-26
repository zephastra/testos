"""Public, index-based drafts. Addresses, local paths, credentials and grants stay local."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import api_flow, flow_draft, journey
from .project_scan import PRIVATE
from .state_check import ERRORS

Row = dict[str, Any]


def catalog(root: Path) -> Row:
    try:
        digest, ops = flow_draft.contract(root)
    except (*ERRORS, AttributeError, IndexError):
        return dict(operations=[], missing=["inline_openapi_3"])
    routes: list[str] = []
    choices = []
    for i, op in enumerate(ops, 1):
        group = op["path"].split("{")[0].rstrip("/")
        if group not in routes:
            routes.append(group)
        choices.append(
            dict(
                index=i,
                method=op["method"],
                group=routes.index(group) + 1,
                previous_id=op["dynamic"],
                inputs=list(op["body"].values()),
                constraints=[
                    {
                        key: field[key]
                        for key in ("type", "minimum", "maximum", "minLength", "maxLength")
                        if key in field and (key == "type" or type(field[key]) is int)
                    }
                    for field in op["inputs"].values()
                ],
                outputs=sorted(op["fields"].values()),
                status=op["status"],
            )
        )
    return dict(
        asset=digest,
        operations=choices,
        missing=[] if (root / "spec.md").is_file() else ["spec.md"],
        instruction="Optional inline proposal. Use objective journey, asset from this catalog, "
        "and recipe as a JSON string containing line (1-based in public spec.md) and steps. "
        "Each step uses op (1-based catalog index), expect, optional body, effects, "
        "workers, conflicts, stable_ms and correlate "
        "as in guide.journey. For dynamic IDs supply source and id_field. Only public field "
        "names, synthetic integers, booleans, null and numeric text for server rows. "
        "Do not guess field names, effects or expected results. No local file edits needed.",
    )


def unique(pairs: list[tuple[str, Any]]) -> Row:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key")
    return result


def expand(root: Path, recipe: str, asset: str | None) -> Row:
    if not 1 <= len(recipe) <= 8192 or PRIVATE.search(recipe):
        raise ValueError("Only synthetic public inputs")
    digest, ops = flow_draft.contract(root)
    if digest != asset:
        raise ValueError("Rediscover the operation catalog")
    raw = json.loads(recipe, object_pairs_hook=unique)
    if (
        not isinstance(raw, dict)
        or set(raw) != {"line", "steps"}
        or not isinstance(raw["steps"], list)
        or not 2 <= len(raw["steps"]) <= 8
    ):
        raise ValueError("Expected a citation and bounded steps")
    steps: list[Row] = []
    for item in raw["steps"]:
        if not isinstance(item, dict) or item.keys() - {
            "op",
            "body",
            "expect",
            "effects",
            "source",
            "id_field",
            "correlate",
            "workers",
            "conflicts",
            "stable_ms",
        }:
            raise ValueError("Only observed operations")
        index = item.pop("op")
        if type(index) is not int or not 1 <= index <= len(ops):
            raise ValueError("Unknown operation")
        op = ops[index - 1]
        step = dict(item, method=op["method"], path=op["path"], status=op["status"])
        if op["dynamic"]:
            source = item["source"]
            if type(source) is not int or not 1 <= source <= len(steps):
                raise ValueError("Unknown predecessor")
            step["allowed_id"] = steps[source - 1]["expect"][item["id_field"]]
        steps.append(step)
    draft = journey.Draft.model_validate(dict(document="spec.md", line=raw["line"], steps=steps))
    for s in draft.steps:
        for fields in [s.body, s.expect, *(effect.row for effect in s.effects)]:
            api_flow.public(fields)
            if any(
                isinstance(v, str) and not re.fullmatch("-?[0-9]{1,24}", v) for v in fields.values()
            ):
                raise ValueError("No free text in inline samples")
    return draft.model_dump()
