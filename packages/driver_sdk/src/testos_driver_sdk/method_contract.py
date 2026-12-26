"""Portable capability descriptions. Consumers must not use metadata as grants."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MethodContract:
    inputs: tuple[str, ...]
    permissions: tuple[str, ...]
    effects: tuple[str, ...]
    evidence: tuple[str, ...]
    recovery: str

    def __post_init__(self) -> None:
        for values in (
            self.inputs,
            self.permissions,
            self.effects,
            self.evidence,
            (self.recovery,),
        ):
            if (
                not isinstance(values, tuple)
                or not values
                or len(values) > 16
                or any(
                    not isinstance(token, str) or not re.fullmatch("[a-z][a-z0-9_]{0,63}", token)
                    for token in values
                )
            ):
                raise ValueError("Use bounded public contract identifiers")

    def describe(self) -> dict[str, Any]:
        return dict(
            protocol="capability/1",
            inputs=list(self.inputs),
            permissions=list(self.permissions),
            effects=list(self.effects),
            evidence=list(self.evidence),
            recovery=self.recovery,
            requires_review=True,
        )
