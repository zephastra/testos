"""Portable observations only. No selectors, user content, credentials or execution grants."""

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .form import PUBLIC

Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Action = Literal["activate", "expand", "fill", "select", "toggle", "switch", "drag"]
Limit = Annotated[int, Field(ge=0, le=500)]


class Surface(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    schema_id: Literal["ui.state/1"] = "ui.state/1"
    structure: Digest
    state: Digest
    controls: Limit
    visible: Limit
    disabled: Limit


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    action: Action
    before: Digest
    observed: Digest | None
    after: Digest | None
    result: Literal["UNTESTED", "FAIL", "PASS"]


ACTIONS: dict[str, Action] = {
    "tab": "switch",
    "range": "drag",
    "number": "fill",
    "length": "fill",
    "checkbox": "toggle",
    "radio": "select",
    "date": "fill",
    "time": "fill",
    "select": "select",
    "button": "activate",
    "text": "fill",
    "textarea": "fill",
    "search": "fill",
    "email": "fill",
    "details": "expand",
    "dialog": "expand",
    "aria": "expand",
    "toggle": "expand",
}


class SelectEffect(BaseModel):
    """Reviewed public identifiers for a command. No expressions, URLs or CSS."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    source: Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,47}$")]
    option: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_-]{0,47}$")]
    target: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_-]{0,47}$")]
    kind: Literal["text", "search", "number", "date", "time", "select", "textarea", "checkbox"]

    @model_validator(mode="after")
    def public(self) -> Self:
        if any(PUBLIC.search(v) for v in (self.source, self.option, self.target)):
            raise ValueError("Use only public command identifiers")
        return self


def command_matches(actual: dict[str, Any]) -> bool:
    return (
        actual.get("absent_before") is True
        and actual.get("completed") == 1
        and type(actual["completed"]) is int
        and actual.get("reset") is True
        and type(actual.get("matches")) is int
        and actual["matches"] == 1
        and actual.get("usable") is True
    )


class ToggleObservation(BaseModel):
    """Checked state during one reversible action. Never contains user or window text."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    schema_id: Literal["ui.toggle/1"] = "ui.toggle/1"
    before: bool
    observed: bool | None
    after: bool | None

    def outcome(self) -> Literal["PASS", "FAIL", "UNTESTED"]:
        if self.observed is None or self.after is None:
            return "UNTESTED"
        return "PASS" if self.observed != self.before and self.after == self.before else "FAIL"

    def checks(self) -> dict[str, bool]:
        return {
            "changed": self.observed is not None and self.observed != self.before,
            "restored": self.after == self.before,
        }
