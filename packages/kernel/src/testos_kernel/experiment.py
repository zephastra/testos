import random
import statistics
from collections.abc import Sequence

from testos_contracts import ComparisonResult


def summarize(values: Sequence[float]) -> dict[str, float | int]:
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "median": statistics.median(values),
    }


def compare_median(
    current: Sequence[float],
    baseline: Sequence[float],
    threshold_absolute: float,
    *,
    seed: int = 0,
    iterations: int = 1000,
) -> ComparisonResult:
    if not current or not baseline:
        return ComparisonResult.INCONCLUSIVE

    current_median = statistics.median(current)
    baseline_median = statistics.median(baseline)
    point_difference = current_median - baseline_median

    rng = random.Random(seed)
    differences: list[float] = []
    for _ in range(iterations):
        current_sample = [rng.choice(current) for _ in current]
        baseline_sample = [rng.choice(baseline) for _ in baseline]
        differences.append(statistics.median(current_sample) - statistics.median(baseline_sample))

    differences.sort()
    lower_index = int(0.025 * (len(differences) - 1))
    upper_index = int(0.975 * (len(differences) - 1))
    ci_low = differences[lower_index]
    ci_high = differences[upper_index]

    if ci_low <= 0 <= ci_high:
        return ComparisonResult.NO_REGRESSION
    if point_difference > 0 and ci_high < threshold_absolute:
        return ComparisonResult.NO_REGRESSION
    if point_difference > 0 and ci_low >= threshold_absolute:
        return ComparisonResult.REGRESSION
    return ComparisonResult.INCONCLUSIVE
