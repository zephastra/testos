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
