"""Resolve anonymous text controls against an independently reviewed public sample."""

from collections.abc import Mapping
from typing import Any

from testos_contracts.browser_case import BrowserRule, TextForm

from .project_scan import fingerprint


def bind_controls(
    target: dict[str, Any],
    forms: dict[str, TextForm],
    controls: dict[str, dict[str, str]],
    assignments: dict[str, str],
    prior: Mapping[str, str],
    reference: Mapping[str, str],
) -> BrowserRule:
    """A model suggests a bijection. The known edit row must prove it before any POST."""
    if (
        "fields" in target
        or target.get("delete") is not None
        or set(forms) != {"create", "update"}
        or set(controls) != set(forms)
        or len(reference) != len(set(reference.values()))
        or not all(reference.values())
    ):
        raise ValueError("Missing or ambiguous independent sample")
    ids = [key for page in controls.values() for key in page]
    if len(set(ids)) != len(ids) or set(ids) != set(assignments):
        raise ValueError("Expected one decision per observed field")
    mappings = []
    for op, shape in forms.items():
        names = controls[op]
        if sorted(names.values()) != sorted(c.name for c in shape.controls):
            raise ValueError("Changed control set")
        pairs = {name: assignments[key] for key, name in names.items()}
        if len(pairs) != len(names) or sorted(pairs.values()) != sorted(reference):
            raise ValueError("Use each approved result column exactly once per page")
        mappings.append(pairs)
    fields = mappings[0]
    if mappings[1] != fields or prior != {
        name: fingerprint(reference[column]) for name, column in fields.items()
    }:
        raise ValueError("Proposed binding does not match the independent example")
    rule = BrowserRule(**target, fields=fields)
    for op, form in forms.items():
        form.values(rule, op)
    return rule
