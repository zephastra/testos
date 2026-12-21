"""One GET and its receipts must stay together at either edge of the sample window."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from testos_cli.local_load import build
from testos_k6.compiler import compile_scenario
from testos_k6.parser import iter_points, parse_points


def receipts(key: str, at: float, late: float, failed: int) -> list[str]:
    lines = []
    for metric, delay, value in (
        ("http_req_duration", 0, 28),
        ("http_req_failed", 0, 0),
        ("testos_operation_result", late, 2 * failed),
        ("testos_workflow_failed", late, failed),
    ):
        stamp = (datetime(2026, 12, 21, tzinfo=UTC) + timedelta(seconds=at + delay)).isoformat()
        tags = dict(operation="probe", testos_vu=key[0], testos_sample=key)
        lines.append(
            json.dumps(
                dict(type="Point", metric=metric, data=dict(time=stamp, value=value, tags=tags))
            )
        )
    return lines


def test_pair_edges(tmp_path: Path) -> None:
    plan = build("http://127.0.0.1:9005/a", "ready", "stress", 3, 5, 1)
    assert compile_scenario(plan).count("testos_sample:") == 3
    source = tmp_path / "points.json"
    rows = (
        receipts("1-0", 0, 0, 0)
        + receipts("3-0", 6.99987, 0.00125, 1)
        + receipts("2-1", 7.2, 0.001, 0)
        + receipts("3-1", 11.999, 0.002, 1)
    )
    source.write_text("\n".join(reversed(rows)))
    actual = parse_points(source, run_id="edges", scenario=plan)
    assert actual.request_count == actual.metrics["workflow_completed.count"] == 2
    assert actual.metrics["operation_probe.assertion_failed"] == 1
    assert actual.metrics["workflow_failed.rate"] == 0.5
    del plan.driver_options["receipt_clock"]
    assert "testos_sample" not in compile_scenario(plan)
    assert list(iter_points(rows))[6][1] > list(iter_points(rows))[4][1]


def test_no_guessing() -> None:
    rows = receipts("1-0", 0, 0, 0)
    for invalid in (
        rows[:3],
        rows + rows,
        [*rows[:3], receipts("2-0", 0, 0, 0)[3]],
        [*rows[:3], receipts("1-0", 0, 0, 1)[3]],
    ):
        with pytest.raises(ValueError):
            list(iter_points(invalid, pair=True))
