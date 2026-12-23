"""Portable observations only. No selectors, user content, credentials or execution grants."""

from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from .form import PUBLIC

Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Action = Literal[
    "activate",
    "expand",
    "fill",
    "select",
    "toggle",
    "switch",
    "drag",
    "hover",
    "scroll",
    "upload",
    "navigate",
]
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
    "link": "navigate",
    "fragment": "navigate",
    "panel": "expand",
    "icon_menu": "expand",
    "dialog_open": "expand",
    "pressed": "toggle",
    "nav_toggle": "toggle",
    "cycle": "switch",
    "multi": "select",
    "hover": "hover",
    "scroll": "scroll",
    "upload": "upload",
    "tab": "switch",
    "range": "drag",
    "number": "fill",
    "stepped": "fill",
    "pattern": "fill",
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


# No raw strings from labels, names, values, patterns or placeholders.
Autocomplete = Literal[
    "name",
    "given-name",
    "family-name",
    "organization",
    "email",
    "postal-code",
    "street-address",
    "address-line1",
    "tel",
    "url",
]


class FieldContext(BaseModel):
    """Finite relationships only. No site labels, names or values."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    name_source: Literal["label", "aria", "reference", "placeholder", "none"]
    group: Literal["dialog", "fieldset", "form", "none"]
    keyboard: Literal["numeric", "decimal", "tel", "email", "url", "search", "other"]
    search: bool
    property: Literal[
        "email",
        "telephone",
        "postalCode",
        "streetAddress",
        "price",
        "quantity",
        "identifier",
        "description",
        "url",
        "none",
        "ambiguous",
    ]


class FieldHint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    ordinal: int = Field(ge=0, le=499)
    required: bool
    autocomplete: Autocomplete | None = None
    context: FieldContext | None = None
    minimum_length: int | None = Field(default=None, ge=0, le=524288)
    maximum_length: int | None = Field(default=None, ge=0, le=524288)
    bounds: list[Annotated[str, Field(pattern=r"^-?[0-9]{1,8}(?:\.[0-9]{1,4})?$")]] | None = Field(
        default=None, min_length=3, max_length=3
    )

    @model_serializer(mode="wrap")
    def compact(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.context is None:
            data.pop("context", None)
        return data

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if self.bounds and (
            float(self.bounds[0]) >= float(self.bounds[1])
            or float(self.bounds[2]) <= 0
            or self.minimum_length is not None
            or self.maximum_length is not None
        ):
            raise ValueError("Invalid bounds")
        if (
            self.minimum_length is not None
            and self.maximum_length is not None
            and self.minimum_length > self.maximum_length
        ):
            raise ValueError("Invalid lengths")
        return self


# The browser only accepts a recipe name. It never takes model-generated input text.
FIELD_SAMPLES = {
    "email": "testos@example.test",
    "name": "Alex Doe",
    "organization": "Sample Co",
    "phone": "2025550142",
    "postal_code": "12345",
    "address": "1 Sample St",
    "url": "https://example.test/",
    "query": "sample",
    "identifier": "A01234",
    "description": "Sample note",
    "quantity": "12",
    "amount": "12.50",
    "date": "2024-02-29",
    "time": "12:30",
}


def field_sample(recipe: str, hint: FieldHint) -> str:
    """Adapt synthetic text only. Never shorten a URL, date, telephone or other typed value."""
    if not recipe.startswith("fit."):
        return FIELD_SAMPLES.get(recipe, "")
    purpose = recipe[4:]
    if purpose not in ("name", "organization", "query", "identifier", "description"):
        return ""
    sample = FIELD_SAMPLES[purpose]
    low = max(3, hint.minimum_length or 0)
    high = min(64, hint.maximum_length if hint.maximum_length is not None else 64)
    if low > high:
        return ""
    size = max(low, min(len(sample), high))
    return sample[:size].rstrip().ljust(size, "0" if purpose == "identifier" else "x")


class FieldTrial(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    hint: FieldHint
    recipe: str | None = None
    caption_sha: Digest | None = None

    @model_serializer(mode="wrap")
    def legacy_trial(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.caption_sha is None:
            data.pop("caption_sha", None)
        return data

    @model_validator(mode="after")
    def approved_sample(self) -> Self:
        if self.recipe is not None:
            sample = field_sample(self.recipe, self.hint)
            if (
                not sample
                or self.hint.bounds is not None
                or len(sample) < (self.hint.minimum_length or 0)
                or self.hint.maximum_length is not None
                and len(sample) > self.hint.maximum_length
            ):
                raise ValueError("Incompatible field sample")
        return self
