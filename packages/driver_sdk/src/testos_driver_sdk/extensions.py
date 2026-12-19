"""Author inert SDK 1 recipes. The shared CLI validates and seals the manifest."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, NotRequired, TypedDict


class Preset(TypedDict):
    op: Literal["browser", "get", "load", "replay", "source", "measure", "assert"]
    mobile: NotRequired[bool]
    dark: NotRequired[bool]
    field: NotRequired[Literal["loaded", "registered", "failed", "verified", "findings", "gaps"]]
    input: NotRequired[Literal["samples", "dataset", "requirement", "target"]]


@dataclass
class Extension:
    id: str
    name: str
    version: str
    _recipes: list[dict[str, object]] = field(default_factory=list, init=False)

    def add(self, key: str, name: str, *steps: Preset) -> None:
        if not steps or len(steps) > 8 or len(self._recipes) >= 16:
            raise ValueError("Expected 1–8 steps per recipe and at most 16 recipes")
        if any(row["id"] == key for row in self._recipes):
            raise ValueError("Duplicate recipe ID")
        self._recipes.append({"id": key, "name": name, "steps": [dict(s) for s in steps]})

    def write(self, target: Path) -> None:
        if not self._recipes or not self.id.startswith("local."):
            raise ValueError("Expected a local extension with recipes")
        manifest = {
            "sdk": 1,
            "id": self.id,
            "version": self.version,
            "name": self.name,
            "recipes": self._recipes,
        }
        with target.open("x", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
