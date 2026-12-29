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


def catalog(root: Path, specs: list[Path] | None = None) -> Row:
    try:
        digest, ops = flow_draft.contract(root, specs)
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
                # Sorted keys keep column positions stable across JSON reformatting.
                result_slots=[op["fields"][k] for k in sorted(op["fields"])],
                input_slots=[op["inputs"][k]["type"] for k in op["inputs"]],
                status=op["status"],
            )
        )
    chains = flow_draft.candidates([dict(row, route_group=row["group"]) for row in choices])
    return dict(
        suggested_chains=chains,
        asset=digest,
        operations=choices,
        missing=[] if (root / "spec.md").is_file() else ["spec.md"],
        instruction="Optional inline proposal. Use objective journey, asset from this catalog, "
        "and recipe as a JSON string containing line (1-based in public spec.md) and steps. "
        "Each step uses op (1-based catalog index), expect, optional body, effects, "
        "or values (array in input_slots order) and expect_at (object keyed by 1-based "
        "result_slots numbers as strings). For dynamic IDs id_slot selects a prior result. "
        "Use positions only with independently confirmed field meanings. "
        "Instead of values, sample_index (1..1000) generates constrained integer or boolean "
        "inputs only for non-enumerated fields. Never derive expectations from samples. "
        "Review suggested chains before proposing. Optional fields include "
        "workers, conflicts, stable_ms and correlate "
        "as in guide.journey. For IDs supply source and either id_slot or id_field. "
        "Only public field "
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
    selected: list[int] = []
    for item in raw["steps"]:
        if not isinstance(item, dict) or item.keys() - {
            "op",
            "values",
            "sample_index",
            "expect_at",
            "id_slot",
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
        if "sample_index" in item:
            seed = item.pop("sample_index")
            if (
                "values" in item
                or "body" in item
                or type(seed) is not int
                or not 1 <= seed <= 1000
                or not op["inputs"]
                or any(
                    field["type"] not in ("integer", "boolean") or "enum" in field
                    for field in op["inputs"].values()
                )
            ):
                raise ValueError("Select explicit inputs for ambiguous sample constraints")
            item["values"] = [flow_draft.sample(field, seed) for field in op["inputs"].values()]
        if "values" in item:
            values = item.pop("values")
            if not isinstance(values, list) or "body" in item:
                raise ValueError("Use one input form")
            item["body"] = dict(zip(op["inputs"], values, strict=True))
        if "expect_at" in item:
            expected = item.pop("expect_at")
            slots = {str(i): k for i, k in enumerate(sorted(op["fields"]), 1)}
            if (
                not isinstance(expected, dict)
                or "expect" in item
                or not expected
                or not expected.keys() <= slots.keys()
            ):
                raise ValueError("Specify independent expectations for known results")
            item["expect"] = {slots[k]: value for k, value in expected.items()}
        if "id_slot" in item:
            position = item.pop("id_slot")
            prior = item.get("source")
            if (
                not op["dynamic"]
                or "id_field" in item
                or type(prior) is not int
                or not 1 <= prior <= len(steps)
                or type(position) is not int
            ):
                raise ValueError("Select one preceding result")
            names = sorted(ops[selected[prior - 1] - 1]["fields"])
            if (
                not 1 <= position <= len(names)
                or names[position - 1] not in steps[prior - 1]["expect"]
            ):
                raise ValueError("Only a previously expected result can supply an ID")
            item["id_field"] = names[position - 1]
        step = dict(item, method=op["method"], path=op["path"], status=op["status"])
        if op["dynamic"]:
            source = item["source"]
            if type(source) is not int or not 1 <= source <= len(steps):
                raise ValueError("Unknown predecessor")
            step["allowed_id"] = steps[source - 1]["expect"][item["id_field"]]
        steps.append(step)
        selected.append(index)
    draft = journey.Draft.model_validate(dict(document="spec.md", line=raw["line"], steps=steps))
    for s in draft.steps:
        for fields in [s.body, s.expect, *(effect.row for effect in s.effects)]:
            api_flow.public(fields)
            if any(
                isinstance(v, str) and not re.fullmatch("-?[0-9]{1,24}", v) for v in fields.values()
            ):
                raise ValueError("No free text in inline samples")
    return draft.model_dump()
