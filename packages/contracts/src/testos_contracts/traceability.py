"""Versioned test intent, executable checks, and non-secret input data."""

import re
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .references import VersionRef
from .scenario import Slo


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    description: str = Field(min_length=1, max_length=4000)


class CodeScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    repository: str = Field(max_length=150, pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*$")
    paths: list[str] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def normalize(self) -> Self:
        self.repository = self.repository.lower()
        for path in self.paths:
            if (
                len(path) > 512
                or not path.isprintable()
                or any(c in path for c in "\\*?[]")
                or any(p in {"", ".", ".."} for p in path.removesuffix("/").split("/"))
            ):
                raise ValueError("Use a relative file or directory ending in /, without globs")
        self.paths = list(dict.fromkeys(self.paths))
        return self


class RequirementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(min_length=1, max_length=8000)
    source_kind: Literal["human_spec", "document", "ai_inferred"] = "human_spec"
    source_ref: str = Field(min_length=1, max_length=2000)
    source_version: str = Field(min_length=1, max_length=256)
    confirmed: bool = False
    code_scope: CodeScope | None = None
    criteria: list[Criterion] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def unique_criteria(self) -> Self:
        if len({c.id for c in self.criteria}) != len(self.criteria):
            raise ValueError("criterion IDs must be unique")
        return self


class DatasetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=8000)
    parameters: dict[str, str] = Field(default_factory=dict, max_length=50)
    preparation: str = Field(default="", max_length=4000)
    cleanup: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def non_secret_inputs(self) -> Self:
        for key, value in self.parameters.items():
            if not key or len(key) > 128 or len(value) > 2000:
                raise ValueError("dataset parameter is too long or has no name")
            if re.search(r"password|passwd|secret|token|authorization|cookie|api.?key", key, re.I):
                raise ValueError("dataset must not contain credential parameters")
        return self


class CriterionRef(VersionRef):
    criterion_id: str = Field(min_length=1, max_length=64)


class CaseCheck(Slo):
    requirement: CriterionRef

    @model_validator(mode="after")
    def supported_check(self) -> Self:
        supported = {
            "http_req_duration": r"p\((?:95|99)\)\s*(?:<=|<)\s*\d+(?:\.\d+)?",
            "http_req_failed": r"rate\s*(?:<=|<)\s*(?:0(?:\.\d+)?|1(?:\.0+)?)",
        }
        if self.metric not in supported or not re.fullmatch(
            supported[self.metric], self.expression
        ):
            raise ValueError("only p95/p99 latency and HTTP error-rate upper bounds are supported")
        return self


class BrowserCaseCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["browser"] = "browser"
    metric: Literal["browser_assertion"] = "browser_assertion"
    expression: str = Field(min_length=2, max_length=4000)
    step_index: int = Field(ge=0, le=99)
    requirement: CriterionRef


class TestCaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=256)
    preconditions: str = Field(default="", max_length=4000)
    steps: list[str] = Field(min_length=1, max_length=50)
    expected_result: str = Field(min_length=1, max_length=4000)
    dataset: VersionRef | None = None
    checks: list[CaseCheck | BrowserCaseCheck] = Field(min_length=1, max_length=50)


class TestAsset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["requirement", "test_case", "dataset"]
    id: str
    version: int
    tenant_id: str
    owner_principal_id: str
    created_at: datetime
    content: dict[str, object]
