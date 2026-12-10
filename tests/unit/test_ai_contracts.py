import pytest
from pydantic import ValidationError
from testos_contracts import BrowserScenario
from testos_contracts.ai import AIPlan, AIProviderInput, AITaskInput, plan_hash, validate_plan


def plan(steps=None):
    return AIPlan.model_validate(
        {
            "title": "检查页面",
            "summary": "验证用户提供的文字要求",
            "requirements": [
                {
                    "id": "r1",
                    "title": "页面文字",
                    "source_quote": "正文包含 Ready",
                    "expected_result": "正文包含 Ready",
                }
            ],
            "cases": [
                {
                    "id": "c1",
                    "title": "页面断言",
                    "requirement_id": "r1",
                    "steps": steps
                    or [
                        {
                            "type": "assert",
                            "assertion": {
                                "kind": "text_contains",
                                "locator": {"strategy": "css", "value": "body"},
                                "text": "Ready",
                            },
                        }
                    ],
                }
            ],
            "questions": [],
            "limitations": ["不覆盖登录"],
            "data_effects": "仅访问页面",
        }
    )


def test_source_quotes_and_hash_are_enforced():
    request = AITaskInput(
        goal="检查页面", requirements="正文包含 Ready", target_url="https://example.test/"
    )
    valid = plan()
    validate_plan(valid, request)
    before = plan_hash(valid)
    altered = valid.model_copy(update={"summary": "changed"})
    assert plan_hash(altered) != before
    wrong = valid.model_dump()
    wrong["requirements"][0]["source_quote"] = "invented rule"
    with pytest.raises(ValueError, match="验收来源"):
        validate_plan(AIPlan.model_validate(wrong), request)


def test_read_only_mode_rejects_clicks_and_empty_assertions():
    with pytest.raises(ValidationError, match="隔离"):
        BrowserScenario.model_validate(
            {
                "id": "x",
                "target": "x",
                "environment": "test",
                "authorization": "x",
                "target_url": "https://example.test/",
                "steps": [
                    {"type": "click", "locator": {"strategy": "css", "value": "button"}},
                    *plan().cases[0].steps,
                ],
            }
        )
    with pytest.raises(ValidationError, match="非空"):
        BrowserScenario.model_validate(
            {
                "id": "x",
                "target": "x",
                "environment": "test",
                "authorization": "x",
                "target_url": "https://example.test/",
                "steps": [{"type": "assert", "assertion": {"kind": "url_contains", "text": ""}}],
            }
        )


def test_provider_url_rejects_embedded_credentials_and_key_is_excluded():
    with pytest.raises(ValueError):
        AIProviderInput(base_url="https://user:pass@example.test/v1", model="x")
    provider = AIProviderInput(base_url="https://example.test/v1", model="x", api_key="secret")
    assert "secret" not in str(provider.model_dump()) and "secret" not in repr(provider)
    pending = AIPlan(
        title="缺少需求",
        summary="请补充预期",
        requirements=[],
        cases=[],
        questions=["预期结果是什么？"],
        data_effects="尚未执行",
    )
    assert pending.questions
