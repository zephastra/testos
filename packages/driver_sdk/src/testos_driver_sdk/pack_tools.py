"""Offline author diagnostics, without project access or executable hooks."""

from __future__ import annotations

import json
from itertools import zip_longest
from typing import Any, Literal

from pydantic import Field

from .check_pack import CheckPack, Data


class Expectations(Data):
    outcomes: list[Literal["PASS", "BLOCK", "INCONCLUSIVE"]] = Field(min_length=1, max_length=8)


def differences(previous: CheckPack, proposed: CheckPack) -> list[dict[str, Any]]:
    """Compare contract positions without exposing paths or business values."""
    changes = []
    for i, (old, new) in enumerate(zip_longest(previous.checks, proposed.checks), 1):
        if old is None or new is None:
            fields = ["added" if new else "removed"]
        else:
            fields = [
                key
                for key in type(old).model_fields
                if json.dumps(getattr(old, key), sort_keys=True, allow_nan=False)
                != json.dumps(getattr(new, key), sort_keys=True, allow_nan=False)
            ]
        if fields:
            changes.append(dict(index=i, fields=fields))
    return changes


def audit_changes(previous: CheckPack | None, proposed: CheckPack) -> list[dict[str, Any]]:
    """Summarize review risks without disclosing criteria or judging business equivalence."""
    if previous is None:
        return [
            dict(index=i, fields=["added"], review=["new_check"])
            for i in range(1, len(proposed.checks) + 1)
        ]
    rows = differences(previous, proposed)
    for row in rows:
        pos = row["index"] - 1
        fields = set(row["fields"])
        reasons = []
        if "removed" in fields:
            reasons.append("required_removed" if previous.checks[pos].required else "removed")
        if "added" in fields:
            reasons.append("new_check")
        if "required" in fields:
            reasons.append("now_required" if proposed.checks[pos].required else "now_optional")
        if fields & {"method", "version"}:
            reasons.append("runtime_changed")
        if fields & {"reference", "limit"}:
            reasons.append("expectation_changed")
        if "sources" in fields:
            reasons.append("source_scope_changed")
        row["review"] = reasons
    return rows
