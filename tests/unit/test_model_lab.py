from copy import deepcopy

import pytest
from testos_cli.model_lab import benchmark, fixture
from testos_kernel.machines import compare


def test_calibration() -> None:
    data = benchmark()
    assert (data["faults"], data["smoke"], data["depth2"], data["testos"]) == (6, 2, 3, 6)
    assert data["depth4"] == 6 and data["clean_blocks"] == 0
    assert len(data["rows"]) == 54
    for row in data["rows"]:
        ok = row["stage"] == "control"
        assert row["result"]["plan"] != row["result"]["snapshot"]
        assert row["result"]["gate"] == ("PASS" if ok else "BLOCK")
        assert row["reproduced"] is not ok


def test_budget_and_schema() -> None:
    rule, cases, _ = fixture("refund")
    assert compare(rule, cases["late_dispatch"])["path"] == ["pay", "cancel", "refund", "deliver"]
    assert compare(rule, rule, 1)["gate"] == "INCONCLUSIVE"
    broken = deepcopy(rule)
    del broken["states"]["paid"]["next"]["cancel"]
    with pytest.raises(ValueError):
        compare(rule, broken)
