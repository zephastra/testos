"""Public control constraints shared by discovery, data generation and execution."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .form import PUBLIC, Name, Number, Route


class PublicSpec(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class FieldShape(PublicSpec):
    kind: Literal["number", "text", "email", "select"]
    required: bool
    low: Number | None = None
    high: Number | None = None
    step: int = Field(default=1, ge=1, le=10**9)
    options: list[Number] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def limits(self) -> Self:
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ValueError("Inverted bounds")
        if self.kind == "select":
            if (
                not self.options
                or len(self.options) != len(set(self.options))
                or self.low is not None
                or self.high is not None
            ):
                raise ValueError("Use unambiguous public integer options")
        elif self.options:
            raise ValueError("Unexpected options")
        if self.kind != "number" and self.step != 1:
            raise ValueError("Unexpected step")
        return self

    def accepts(self, value: int | str) -> bool:
        if self.kind == "select":
            return type(value) is int and value in self.options
        if (self.kind == "number") != (type(value) is int):
            return False
        n = len(value) if isinstance(value, str) else value
        return (
            (self.low is None or n >= self.low)
            and (self.high is None or n <= self.high)
            and (n - (self.low or 0)) % self.step == 0
        )

    def sample_length(self) -> int:
        """Bound synthetic ASCII samples, including the reserved email suffix."""
        if self.kind not in ("text", "email"):
            raise ValueError("Expected a text control")
        min_len, default, max_len = (17, 32, 80) if self.kind == "email" else (1, 16, 96)
        low = max(self.low or 0, min_len)
        high = min(self.high if self.high is not None else max_len, max_len)
        if low > high:
            raise ValueError("No safe synthetic length")
        return min(high, max(default, low))

    def boundaries(self) -> list[int]:
        if self.kind == "select":
            return sorted(self.options)
        if self.low is None or self.high is None:
            return []
        n = (self.high - self.low) // self.step
        return sorted({self.low + i * self.step for i in (0, 1, n // 2, n - 1, n) if 0 <= i <= n})


class FormShape(PublicSpec):
    form_id: Name
    submit: Route
    output_id: Name
    fields: dict[Name, FieldShape] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def public(self) -> Self:
        if any(PUBLIC.search(v) for v in (self.form_id, self.output_id, self.submit, *self.fields)):
            raise ValueError("Only public synthetic controls")
        return self


class Binding(PublicSpec):
    """Operator-supplied facts. No application-generated expected result."""

    source: Name
    role: Name
    entry: Route
    result: Route
    readback: Route
    api_field: list[Name] = Field(min_length=1, max_length=5)
    metric: Literal["rows", "total"]
    table: Name
    key: Name
    column: Name
    pages: dict[Literal["create", "update", "delete"], Route]

    @model_validator(mode="after")
    def distinct(self) -> Self:
        paths = [self.entry, self.result, self.readback, *self.pages.values()]
        if (
            "create" not in self.pages
            or "delete" in self.pages
            and "update" not in self.pages
            or len(paths) != len(set(paths))
            or self.key.lower() == self.column.lower()
            or any(
                PUBLIC.search(v)
                for v in (
                    *paths,
                    self.source,
                    self.role,
                    self.table,
                    self.key,
                    self.column,
                    *self.api_field,
                )
            )
        ):
            raise ValueError("Use distinct reviewed public pages and fields")
        return self


class Move(PublicSpec):
    operation: Literal["create", "update", "delete"]
    slot: int = Field(ge=1, le=6)
    value: Number | None = None
