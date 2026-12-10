import hashlib
import json
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .browser import BrowserScenario


class AIProviderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str = Field(min_length=1, max_length=2048)
    model: str = Field(min_length=1, max_length=128)
    api_key: str | None = Field(default=None, max_length=4096, repr=False, exclude=True)
    clear_key: bool = False
    max_daily_plans: int = Field(default=20, ge=1, le=1000)
    max_output_tokens: int = Field(default=4000, ge=500, le=8000)

    @model_validator(mode="after")
    def endpoint(self) -> Self:
        u = urlsplit(self.base_url)
        if (
            not u.hostname
            or u.username
            or u.password
            or u.query
            or u.fragment
            or (u.scheme not in {"http", "https"})
        ):
            raise ValueError("模型地址必须是无凭据、查询参数的 HTTP(S) 地址")
        if u.scheme == "http" and u.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("远程模型服务必须使用 HTTPS")
        return self


class AITaskInput(BaseModel):
    request_id: str | None = Field(default=None, min_length=16, max_length=80)
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=3, max_length=4000)
    requirements: str = Field(min_length=3, max_length=16000)
    target_url: str = Field(min_length=1, max_length=2048)
    target: str = Field(default="reference-target", min_length=1, max_length=128)
    authorization: str = Field(default="local-reference-target", min_length=1, max_length=128)
    environment: str = Field(default="local", pattern="^(local|test|staging)$")
    data_mode: Literal["page_checks", "isolated_reference"] = "page_checks"
    timeout_seconds: int = Field(default=60, ge=10, le=180)


class AIRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern="^[a-zA-Z0-9_-]{1,40}$")
    title: str = Field(min_length=1, max_length=256)
    source_quote: str = Field(min_length=2, max_length=1000)
    expected_result: str = Field(min_length=1, max_length=2000)


class AICase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern="^[a-zA-Z0-9_-]{1,40}$")
    title: str = Field(min_length=1, max_length=256)
    requirement_id: str
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=30)


class AIPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=256)
    summary: str = Field(min_length=1, max_length=4000)
    requirements: list[AIRequirement] = Field(min_length=0, max_length=15)
    cases: list[AICase] = Field(min_length=0, max_length=10)
    questions: list[str] = Field(default_factory=list, max_length=10)
    limitations: list[str] = Field(default_factory=list, max_length=15)
    data_effects: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def links(self) -> Self:
        ids = {r.id for r in self.requirements}
        if len(ids) != len(self.requirements) or len({c.id for c in self.cases}) != len(self.cases):
            raise ValueError("plan IDs must be unique")
        if any(c.requirement_id not in ids for c in self.cases):
            raise ValueError("case references an unknown requirement")
        if not self.questions and (not ids or not self.cases):
            raise ValueError("a ready plan requires executable cases and requirements")
        if not self.questions and ids != {c.requirement_id for c in self.cases}:
            raise ValueError("each planned requirement needs an executable case")
        return self


def plan_hash(plan: AIPlan) -> str:
    return hashlib.sha256(
        json.dumps(
            plan.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def validate_plan(plan: AIPlan, request: AITaskInput) -> None:
    source = request.goal + "\n" + request.requirements
    for requirement in plan.requirements:
        if requirement.source_quote not in source:
            raise ValueError("验收来源必须逐字来自用户提供的目标或需求")
    for case in plan.cases:
        BrowserScenario.model_validate(
            {
                "id": case.id,
                "target": request.target,
                "environment": request.environment,
                "authorization": request.authorization,
                "target_url": request.target_url,
                "steps": case.steps,
                "data_policy": {"mode": request.data_mode},
            }
        )
        if request.data_mode == "page_checks" and any(
            s["type"] not in {"open", "assert", "wait_for", "screenshot"} for s in case.steps
        ):
            raise ValueError("页面检查模式不允许输入、点击或提交；写入测试需要隔离数据提供者")
        for step in case.steps:
            if (
                step["type"] == "open"
                and step.get("url", str(request.target_url)) != request.target_url
            ):
                raise ValueError("首版计划只允许打开已指定的目标页面")
    if sum(len(c.steps) for c in plan.cases) > 80:
        raise ValueError("计划步骤超过首版预算")
