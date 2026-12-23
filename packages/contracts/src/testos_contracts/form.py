"""One reviewed, synthetic local write. No public URL, executable, SQL or credentials."""

import hashlib
import json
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
    lengths: dict[Name, Annotated[int, Field(ge=1, le=96)]] | None = None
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
        if self.lengths is None:
            result.pop("lengths", None)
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
        if self.lengths is not None:
            if not self.lengths or not self.journey:
                raise ValueError("Expected generated public fields")
            for key, length in self.lengths.items():
                mode = self.fields.get(key)
                if mode not in ("case-text", "case-email") or (
                    mode == "case-email" and not 17 <= length <= 80
                ):
                    raise ValueError("Invalid public sample length")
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
                suffix = "@example.invalid" if value == "case-email" else ""
                if self.lengths and key in self.lengths:
                    width = self.lengths[key] - len(suffix)
                    label = (label if width >= len(label) else label[6:]).ljust(width, "x")[:width]
                values[key] = label + suffix
            else:
                values[key] = str(value)
        return values


class SequenceStep(FormPlan):
    """Only accepted as part of a validated, finite lifecycle."""


MAX_RECORDS = 256


class ExpectedChange(BaseModel):
    """A reviewer supplies inputs and independent postconditions before the first write."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    operation: Literal["create", "update", "delete"]
    slot: int = Field(ge=1, le=6)
    input: Number | None
    expected: Number | None
    status: Literal[200, 201, 204]

    @model_validator(mode="after")
    def complete(self) -> Self:
        delete = self.operation == "delete"
        if (self.input is None) != delete or (self.expected is None) != delete:
            raise ValueError(
                "Deletion requires absence, other changes require input and expected value"
            )
        if delete and self.status == 201:
            raise ValueError("Unexpected deletion status")
        return self


class RecordExpectations(BaseModel):
    """Complete, unpaginated public integer projections on already approved reads."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    source: Name
    revision: int = Field(ge=1, le=1_000_000_000)
    role: Name
    table: Name
    key: Name
    column: Name
    result_table: Name
    key_index: int = Field(ge=0, le=31)
    value_index: int = Field(ge=0, le=31)
    api_rows: list[Name] = Field(min_length=1, max_length=5)
    api_key: Name
    api_value: Name
    steps: list[ExpectedChange] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def public(self) -> Self:
        names = (
            self.source,
            self.role,
            self.table,
            self.key,
            self.column,
            self.result_table,
            *self.api_rows,
            self.api_key,
            self.api_value,
        )
        if (
            self.key_index == self.value_index
            or self.api_key == self.api_value
            or any(PUBLIC.search(name) for name in names)
        ):
            raise ValueError("Select distinct public key and value columns")
        return self

    def verify(self, steps: list[SequenceStep]) -> None:
        first = steps[0]
        if len(self.steps) != len(steps) or any(
            getattr(first, k) != getattr(self, k)
            for k in ("source", "role", "table", "key", "column")
        ):
            raise ValueError("Expectations must match the registered source and every step")
        created = 0
        for change, step in zip(self.steps, steps, strict=True):
            if change.operation == "create":
                created += 1
                if change.slot != created:
                    raise ValueError("Assign new slots in order")
            if (
                step.operation != change.operation
                or step.record != first.record + change.slot - 1
                or step.fields.get(self.column) != change.input
                or step.after != change.expected
                or step.expected_status != change.status
                or not step.journey
                or not first.journey
                or step.journey.result != first.journey.result
            ):
                raise ValueError("Submitted action or result differs from the reviewed rule")

    def binding(self, index: int) -> dict[str, Any]:
        return dict(
            revision=self.revision,
            slot=self.steps[index].slot,
            rule_sha=hashlib.sha256(
                json.dumps(self.model_dump(), sort_keys=True).encode()
            ).hexdigest(),
        )


class FormSequence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: Literal[2, 3, 4]
    expectations: RecordExpectations | None = None
    controls: list[Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]] | None = Field(
        default=None, max_length=6
    )
    steps: list[SequenceStep] = Field(min_length=1, max_length=6)

    @model_serializer(mode="wrap")
    def compact(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if self.expectations is None:
            data.pop("expectations", None)
        if self.controls is None:
            data.pop("controls", None)
        return data

    @model_validator(mode="after")
    def consistent(self) -> Self:
        first = self.steps[0]
        if (self.version == 4) != (self.expectations is not None):
            raise ValueError("Only version 4 accepts and requires record expectations")
        if self.expectations:
            self.expectations.verify(self.steps)
        if first.operation != "create" or any(n.journey is None for n in self.steps):
            raise ValueError("Start by creating one new record with independent navigation")
        if any(step.fields.get(step.key) != step.record for step in self.steps):
            raise ValueError("Each submission must explicitly target the approved record")
        if (
            self.version == 2 and (self.controls is not None or any(s.lengths for s in self.steps))
        ) or (self.version in (3, 4) and len(self.controls or []) != len(self.steps)):
            raise ValueError("Expected exactly one control digest per generated action")
        if self.version in (3, 4):
            # Records can be interleaved. Never adopt an existing or retired key.
            active: dict[int, int | None] = {}
            updated: set[int] = set()
            for action in self.steps:
                k = action.record
                if any(
                    getattr(action, field) != getattr(first, field)
                    for field in (
                        "source",
                        "role",
                        "table",
                        "key",
                        "column",
                        "readback",
                        "api_field",
                        "metric",
                    )
                ):
                    raise ValueError("Change of independent rule or target")
                if action.operation == "create":
                    if k in active:
                        raise ValueError("Duplicate or retired record")
                elif (
                    action.operation not in ("update", "delete")
                    or k not in active
                    or active[k] is None
                    or action.before != active[k]
                ):
                    raise ValueError("Expected a live newly created record with matching state")
                elif action.operation == "update":
                    updated.add(k)
                elif k not in updated:
                    raise ValueError("Only delete a new record after verifying its update")
                active[k] = action.after
            return self
        if len(self.steps) < 2:
            raise ValueError("A version 2 sequence requires an update")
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
    if data.get("version") in (2, 3, 4):
        return FormSequence.model_validate(data)
    return FormPlan.model_validate(data)
