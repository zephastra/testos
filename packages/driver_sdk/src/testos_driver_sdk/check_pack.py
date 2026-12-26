"""Public, data-only local recipe format. No entry points or imports from a package."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Data(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Check(Data):
    method: str = Field(pattern=r"^[a-z][a-z0-9_]{0,48}$")
    version: Literal["1"] = "1"
    required: bool = True
    limit: int = Field(ge=0, le=10**9)
    reference: dict[str, Any]
    sources: list[str] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def safe(self) -> Check:
        for item in self.sources:
            if (
                len(item) > 180
                or not item
                or any(s in ("", ".", "..") or s.startswith(".") for s in item.split("/"))
                or any(c in item for c in "\\:\x00")
            ):
                raise ValueError("Use project-relative sources")
        if not self.reference or len(set(self.sources)) != len(self.sources):
            raise ValueError("Specify a baseline and distinct source files")
        return self


class CheckPack(Data):
    format: Literal["testos-checks/1"]
    checks: list[Check] = Field(min_length=1, max_length=8)

    def selected(self, requested: list[int]) -> list[int]:
        if (
            len(set(requested)) != len(requested)
            or not requested
            or any(type(i) is not int or not 1 <= i <= len(self.checks) for i in requested)
        ):
            raise ValueError("Choose distinct observed indexes")
        return [i for i, check in enumerate(self.checks, 1) if check.required or i in requested]


class Bundle(Data):
    """Portable contract only. No observations, history, code, grants or executable hooks."""

    format: Literal["testos-bundle/1"]
    pack: CheckPack
