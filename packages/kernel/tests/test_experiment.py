from testos_contracts import ComparisonResult
from testos_kernel import compare_median


def test_clear_regression() -> None:
    baseline = [100.0] * 20
    current = [150.0] * 20
    assert compare_median(current, baseline, threshold_absolute=10.0) == ComparisonResult.REGRESSION


def test_no_regression_when_difference_is_small() -> None:
    baseline = [100.0] * 20
    current = [102.0] * 20
    assert (
        compare_median(current, baseline, threshold_absolute=10.0)
        == ComparisonResult.NO_REGRESSION
    )


def test_empty_samples_are_inconclusive() -> None:
    assert compare_median([], [100.0], threshold_absolute=10.0) == ComparisonResult.INCONCLUSIVE
