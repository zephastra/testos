from datetime import UTC, datetime, timedelta

import pytest
from testos_cli.local_series import evaluate


def part(index, gate="PASS"):
    start = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(seconds=index * 1803)
    return dict(
        id=str(index),
        plan="fixture",
        started=start.isoformat(),
        finished=(start + timedelta(seconds=1801)).isoformat(),
        profile="soak",
        validity="VALID",
        response="PASS",
        performance="PASS" if gate == "PASS" else "NOT_ASSESSED",
        gate=gate,
        requests=1784,
        p95_ms=12.0,
        window=dict(
            start=start.timestamp() + 0.25,
            end=start.timestamp() + 1800.25,
            first=start.timestamp() + 0.27,
            last=start.timestamp() + 1799.87,
        ),
        timeline=dict(
            windows=[dict(seconds=60, failures=0)] * 30,
            missing_windows=0,
            generator=dict(samples=15, max_sample_gap_seconds=0.1, longest_saturation_seconds=0.0),
            max_gap_seconds=1.1,
        ),
    )


def test_no_extrapolation():
    result = evaluate([part(i, "INCONCLUSIVE") for i in range(4)], 4)
    assert result["gate"] == "INCONCLUSIVE" and result["measured_seconds"] == 7200
    assert result["windows"] == 120 and result["between_runs_seconds"] == [2, 2, 2]
    assert result["between_windows_seconds"] == [3, 3, 3]
    assert result["between_requests_seconds"] == [3.4, 3.4, 3.4]
    assert evaluate([part(0)], 4)["gate"] == "INCONCLUSIVE"
    assert evaluate([part(0, "BLOCK")], 4)["gate"] == "BLOCK"
    assert (
        evaluate([part(0), dict(part(1, "INCONCLUSIVE"), validity="INVALID")], 2)["complete"]
        is False
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(id="0"),
        dict(window=None),
        dict(window=part(0)["window"]),
        dict(plan="else"),
        dict(profile="stress"),
        dict(started=part(0)["started"]),
    ],
)
def test_cannot_combine(change):
    with pytest.raises(ValueError):
        evaluate([part(0), dict(part(1), **change)], 2)
