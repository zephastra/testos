"""One reviewed, synthetic local write. No public URL, executable, SQL or credentials."""

import hashlib
import re
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,47}$")]
Number = Annotated[int, Field(ge=-1_000_000_000, le=1_000_000_000)]
Route = Annotated[str, Field(max_length=128, pattern=r"^/([A-Za-z0-9_-]+/)*[A-Za-z0-9_-]*$")]
PUBLIC = re.compile(
    "password|passwd|secret|credential|cookie|token|auth|api_?key|session|csrf|otp", re.I
)


class Journey(BaseModel):
    """An approved static navigation page, two real links and an independent result page."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    entry: Route
    form_link: Name
    result_link: Name
    result: Route
    output_id: Name
    sample: Name


class FormPlan(BaseModel):
    """The operator reviews the expected record independently of the application's response."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    version: Literal[1] = 1
    journey: Journey | None = None
    source: Name
    role: Name
    page: Route
    submit: Route
    readback: Route
    form_id: Name
    output_id: Name
    fields: dict[
        Name, Number | Literal["synthetic-text", "synthetic-email", "case-text", "case-email"]
    ] = Field(min_length=1, max_length=8)
    table: Name
    key: Name
    column: Name
    api_field: list[Name] = Field(min_length=1, max_length=5)
    metric: Literal["rows", "total"]
    operation: Literal["create", "update", "reject", "delete"]
    record: Number
    before: Number | None
    after: Number | None
    expected_status: Literal[200, 201, 204, 400, 409, 422]

    @model_serializer(mode="wrap")
    def legacy_plan(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        result: dict[str, Any] = handler(self)
        if self.journey is None:
            result.pop("journey", None)
        return result

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            self.key.lower() == self.column.lower()
            or self.table.lower().startswith("sqlite_")
            or self.page == self.readback
            or any(
                PUBLIC.search(n)
                for n in (
                    *self.fields,
                    self.form_id,
                    self.output_id,
                    self.table,
                    self.key,
                    self.column,
                    *self.api_field,
                    self.source,
                    self.role,
                    self.page,
                    self.submit,
                    self.readback,
                )
            )
        ):
            raise ValueError("Use distinct public fields and simple local routes")
        if self.journey:
            j = self.journey
            if (
                len({self.page, self.submit, self.readback, j.entry, j.result}) != 5
                or j.form_link == j.result_link
                or any(PUBLIC.search(item) for item in j.model_dump().values())
            ):
                raise ValueError("Distinct public pages and links required")
        elif any(v in ("case-text", "case-email") for v in self.fields.values()):
            raise ValueError("Generated fields need a reviewed sample identifier")
        if self.operation == "delete":
            if (
                not isinstance(self, SequenceStep)
                or self.before is None
                or self.after is not None
                or self.expected_status not in (200, 204)
                or self.fields != {self.key: self.record}
            ):
                raise ValueError("Delete only the specific new record in an approved sequence")
        elif self.operation == "reject":
            if self.expected_status < 400 or self.before != self.after:
                raise ValueError("A rejection requires no change")
        elif (
            self.expected_status >= 300
            or self.after is None
            or (self.operation == "create") != (self.before is None)
            or self.before == self.after
        ):
            raise ValueError("A successful write needs an explicit change")
        return self

    def synthetic(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for key, value in self.fields.items():
            if value == "synthetic-email":
                values[key] = "example@example.invalid"
            elif value == "synthetic-text":
                values[key] = "TestOSSample"
            elif self.journey and value in ("case-email", "case-text"):
                seed = f"{self.journey.sample}/{self.record}/{key}"
                label = "sample" + hashlib.sha256(seed.encode("ascii")).hexdigest()[:10]
                values[key] = label + ("@example.invalid" if value == "case-email" else "")
            else:
                values[key] = str(value)
        return values


class SequenceStep(FormPlan):
    """Only accepted as part of a validated, finite lifecycle."""


class FormSequence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[2]
    steps: list[SequenceStep] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        first = self.steps[0]
        if first.operation != "create" or any(n.journey is None for n in self.steps):
            raise ValueError("Start by creating one new record with independent navigation")
        if any(step.fields.get(step.key) != step.record for step in self.steps):
            raise ValueError("Each submission must explicitly target the approved record")
        for i, step in enumerate(self.steps[1:], 1):
            if (
                step.operation not in ("update", "delete")
                or (step.operation == "delete" and (i < 2 or i != len(self.steps) - 1))
                or step.before != self.steps[i - 1].after
                or any(
                    getattr(step, key) != getattr(first, key)
                    for key in (
                        "source",
                        "role",
                        "table",
                        "key",
                        "column",
                        "record",
                        "readback",
                        "api_field",
                        "metric",
                    )
                )
                or step.metric != "total"
            ):
                raise ValueError("Keep one rule, role, record and independent total throughout")
        return self


def parse_form(data: dict[str, Any]) -> FormPlan | FormSequence:
    if data.get("version") == 2:
        return FormSequence.model_validate(data)
    return FormPlan.model_validate(data)
