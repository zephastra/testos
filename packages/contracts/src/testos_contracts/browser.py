from datetime import UTC, datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from .references import VersionRef


class BrowserDataPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["page_checks", "isolated_reference"] = "page_checks"
    max_requests: int = Field(default=200, ge=1, le=500)
    fixture_version: Literal["reference-sandbox/1"] = "reference-sandbox/1"


class BrowserScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["browser"] = "browser"
    id: str = Field(min_length=1, max_length=128)
    target: str
    environment: str
    authorization: str
    target_url: HttpUrl
    executor: str = Field(default="playwright", pattern=r"^[a-z][a-z0-9_-]*$")
    driver_options: dict[str, object] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=60, ge=1, le=300)
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=100)
    test_cases: list[VersionRef] = Field(default_factory=list, max_length=50)
    data_policy: BrowserDataPolicy | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_steps(self) -> Self:
        actions = {"open", "click", "type", "press", "select", "wait_for", "assert", "screenshot"}
        assertions = {"url_contains", "visible", "hidden", "text_contains"}
        count = 0
        for step in self.steps:
            kind = step.get("type")
            if kind not in actions:
                raise ValueError(f"unsupported browser step: {kind}")
            if kind in {"click", "type", "press", "select"} and (
                not self.data_policy or self.data_policy.mode != "isolated_reference"
            ):
                raise ValueError("远程交互测试必须使用受支持的隔离数据策略")
            if kind == "assert":
                if step.get("assertion", {}).get("kind") not in assertions:
                    raise ValueError(
                        "remote browser assertions must inspect the page, not host files"
                    )
                if (
                    step["assertion"]["kind"] in {"text_contains", "url_contains"}
                    and not str(step["assertion"].get("text", "")).strip()
                ):
                    raise ValueError("页面断言必须有明确、非空的预期文本")
                count += 1
            if kind == "screenshot":
                name = step.get("name", "screenshot")
                if not isinstance(name, str) or not name or any(c in name for c in "/\\:"):
                    raise ValueError("screenshot name must be a filename component")
        if count == 0:
            raise ValueError("browser scenario requires an explicit assertion")
        return self
