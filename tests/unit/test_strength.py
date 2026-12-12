import pytest
from testos_kernel.strength import Contract, strength


def test_discount_boundary() -> None:
    rule = Contract(
        criterion="discount@1/min",
        function="eligible",
        comparison=">",
        threshold=100,
        examples=[50, 150],
    )
    source = "def eligible(amount): return amount > 100"
    report = strength(source, rule)
    assert report["gate"] == "INCONCLUSIVE"
    assert any(not m["killed"] and m["counterexample"] == 100 for m in report["mutants"])
    rule.examples.append(100)
    assert strength(source, rule)["gate"] == "PASS"
    result = strength(source.replace(">", ">="), rule)
    assert result["gate"] == "BLOCK"
    assert result["counterexamples"] == [{"input": 100, "expected": False, "actual": True}]
    with pytest.raises(ValueError):
        strength("def eligible(amount): return other(amount)", rule)
