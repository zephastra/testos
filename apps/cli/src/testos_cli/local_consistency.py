"""Bounded comparisons of public integer API observations and one local snapshot."""

from __future__ import annotations

import re
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .local_observer import Identifier

Record = dict[str, Any]


class Match(BaseModel):
    """Read nested keys only. Never execute expressions or use endpoint values as paths."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    step: int = Field(ge=1, le=8)
    path: list[Identifier] = Field(min_length=1, max_length=5)
    operation: Literal["integer", "length", "sum"] = "integer"
    field: Identifier | None = None
    database: Literal["rows", "total"]

    @model_validator(mode="after")
    def valid(self) -> Self:
        if (self.operation == "sum") != (self.field is not None):
            raise ValueError("Only sum requires an integer item field")
        if any(
            re.search("token|secret|password|cookie|auth|credential|api_?key", s, re.I)
            for s in (*self.path, self.field or "")
        ):
            raise ValueError("Use only public data")
        return self

    def extract(self, obj: Record) -> int | None:
        value: Any = obj
        for key in self.path:
            if not isinstance(value, dict) or key not in value:
                return None
            value = value[key]
        if self.operation == "integer":
            return value if type(value) is int else None
        if not isinstance(value, list) or len(value) > 10000:
            return None
        if self.operation == "length":
            return len(value)
        total = 0
        for item in value:
            if not isinstance(item, dict) or type(item.get(self.field)) is not int:
                return None
            total += item[self.field]
        return total


class Consistency(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    key_column: Identifier | None = None
    matches: list[Match] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def nonempty(self) -> Self:
        if not self.matches and not self.key_column:
            raise ValueError("No consistency rules")
        return self


def compare(matches: list[Match], values: list[int | None], db: Record) -> list[str]:
    if len(values) != len(matches):
        raise ValueError("Missing observation")
    status = []
    for rule, value in zip(matches, values, strict=True):
        other = db.get(rule.database)
        if type(other) is not int or type(value) is not int:
            status.append("INCONCLUSIVE")
        else:
            status.append("PASS" if other == value else "BLOCK")
    return status
