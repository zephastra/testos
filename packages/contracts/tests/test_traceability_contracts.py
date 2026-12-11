import pytest
from pydantic import ValidationError
from testos_contracts import CaseCheck, Criterion, CriterionRef, DatasetInput, RequirementInput


def test_duplicate_criteria_are_rejected() -> None:
    with pytest.raises(ValidationError):
        RequirementInput(
            id="req",
            title="Latency",
            description="Latency",
            source_ref="spec",
            source_version="v1",
            criteria=[Criterion(id="a", description="A"), Criterion(id="a", description="B")],
        )


@pytest.mark.parametrize("key", ["password", "Authorization", "api_key", "token", "cookie"])
def test_credentials_are_not_dataset_parameters(key: str) -> None:
    with pytest.raises(ValidationError):
        DatasetInput(id="data", title="Input", parameters={key: "sensitive"})


def test_unsupported_checks_cannot_look_executable() -> None:
    with pytest.raises(ValidationError):
        CaseCheck(
            metric="business_balance",
            expression="is correct",
            requirement=CriterionRef(id="req", version=1, criterion_id="a"),
        )
