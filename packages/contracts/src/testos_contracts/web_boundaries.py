"""Separate authorization for negative form checks on one synthetic, immutable key."""

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .web_check import Strict
from .web_flow import Caption, Flow, Name

Text = Annotated[str, StringConstraints(min_length=1, max_length=1024, pattern=r"^[^\p{C}]+$")]


class Boundaries(Strict):
    format: Literal["web-boundaries/1"]
    flow: Flow
    new_button: Caption
    save_button: Caption
    defaults: dict[Name, Caption]
    change: Name
    alternate: Caption
    roundtrip: Text
    required_messages: list[Caption] = Field(min_length=1, max_length=8)
    duplicate_messages: list[Caption] = Field(min_length=1, max_length=8)
    failure_messages: list[Caption] = Field(default_factory=list, max_length=8)
    success_messages: list[Caption] = Field(default_factory=list, max_length=8)
    length_messages: list[Caption] = Field(default_factory=list, max_length=8)
    cleanup_prefix: int | None = Field(default=None, ge=1, le=1023)
    duplicate_policy: Literal["reject"]
    failed_update: Literal["simulate_503"]

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        flow = self.flow
        api = flow.api
        if (
            flow.cookie
            or not flow.cleanup_if_interrupted
            or not flow.has_search
            or not api
            or not api.client_key
            or not api.client_key.collection_check
            or not api.dialog
            or not api.search_read
            or not api.query_form
            or set(flow.fields) != set(api.controls)
            or set(flow.fields) != set(api.client_key.collection_check.columns)
            or set(self.defaults) != set(flow.fields) - {api.marker}
            or self.change not in self.defaults
            or len({self.defaults[self.change], self.alternate, self.roundtrip}) != 3
            or self.roundtrip.strip() != self.roundtrip
            or (self.cleanup_prefix is not None and self.cleanup_prefix >= len(self.roundtrip))
            or not {self.new_button, self.save_button} <= set(flow.captions)
            or not {self.alternate, *self.defaults.values()} <= set(flow.samples)
            or flow.steps < 4 * (len(flow.fields) + 2) + 12
        ):
            raise ValueError("Require complete approved text controls, readback and recovery")
        return self
