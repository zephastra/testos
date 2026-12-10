import pytest
from pydantic import ValidationError
from testos_contracts import CaseCheck, DatasetInput, RequirementInput


def test_duplicate_criteria_are_rejected():
    with pytest.raises(ValidationError):
        RequirementInput(
            id="req",
            title="Latency",
            description="Latency",
            source_ref="spec",
            source_version="v1",
            criteria=[{"id": "a", "description": "A"}, {"id": "a", "description": "B"}],
        )


@pytest.mark.parametrize("key", ["password", "Authorization", "api_key", "token", "cookie"])
def test_credentials_are_not_dataset_parameters(key):
    with pytest.raises(ValidationError):
        DatasetInput(id="data", title="Input", parameters={key: "sensitive"})


def test_unsupported_checks_cannot_look_executable():
    with pytest.raises(ValidationError):
        CaseCheck(
            metric="business_balance",
            expression="is correct",
            requirement={"id": "req", "version": 1, "criterion_id": "a"},
        )
