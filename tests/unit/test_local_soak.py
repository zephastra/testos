import json
from datetime import UTC, datetime, timedelta

import pytest
from testos_cli.local_load import build
from testos_cli.local_soak import timeline
from testos_k6.parser import parse_points


def data(tmp_path, length, seconds):
    path = tmp_path / "points.json"
    plan = build("http://127.0.0.1:9023/check", "ready", "soak", 1, length, None)
    with path.open("w", encoding="utf8") as file:
        for i in seconds:
            stamp = (datetime(2026, 12, 20, tzinfo=UTC) + timedelta(seconds=i)).isoformat()
            for metric, value in (
                ("http_req_duration", 10 if i < 120 else 250),
                ("testos_operation_result", 2 if i == 122 else 0),
            ):
                print(
                    json.dumps(
                        dict(
                            type="Point",
                            metric=metric,
                            data=dict(time=stamp, value=value, tags=dict(operation="probe")),
                        )
                    ),
                    file=file,
                )
    obs = parse_points(path, run_id="synthetic", scenario=plan)
    return path, plan, obs


def test_detect_late_error_with_gap(tmp_path):
    args = data(tmp_path, 180, [0, 1, 2, 120, 121, 122])
    bounds = {}
    result = timeline(*args, bounds=bounds)
    assert bounds["end"] - bounds["start"] == 180
    assert bounds["last"] - bounds["first"] == 122
    assert result == timeline(*args)
    assert result["max_gap_seconds"] == 118
    assert result["missing_windows"] == 1
    first, middle, last = result["windows"]
    assert first["p95_ms"] == 10 and first["failures"] == 0
    assert middle["failures"] is None and middle["p95_ms"] is None
    assert last["p95_ms"] == 250 and last["failures"] == 1


def test_short_tail_and_outside_window(tmp_path):
    args = data(tmp_path, 121, [0, 60, 120, 121, 122])
    windows = timeline(*args)["windows"]
    assert [w["seconds"] for w in windows] == [60, 61]
    assert sum(w["requests"] for w in windows) == 3
    assert sum(w["failures"] for w in windows) == 0


@pytest.mark.parametrize("change", ["count", "latency", "result", "truncated"])
def test_timeline_must_match_observations(tmp_path, change):
    path, plan, obs = data(tmp_path, 180, [0, 60, 120, 122])
    if change == "count":
        obs = obs.model_copy(update={"request_count": 5})
    if change == "latency":
        obs.metrics["operation_probe.p95"] = 4
    if change == "result":
        obs.metrics["operation_probe.rate"] = 0
    if change == "truncated":
        path.write_text("")
    with pytest.raises(ValueError):
        timeline(path, plan, obs)


def test_generator_streak_and_timing(tmp_path):
    from testos_cli.local_soak import generator

    path, plan, obs = data(tmp_path, 10, [0, 1, 2, 3])
    cpu = tmp_path / "generator.json"
    cpu.write_text(json.dumps([[1, 1, 0.9], [2, 1, 0.9], [3, 1, 0.2], [4, 1, 1.0]]))
    obs = obs.model_copy(update=dict(generator_cpu_max=1.0, generator_cpu_sustained_max_seconds=2))
    series = generator(cpu, plan, obs)
    assert series["saturation_end_seconds"] == 2
    assert series["longest_saturation_seconds"] == 2
    assert series["max_sample_gap_seconds"] == 6
    for samples in ([[1, 1, 1.0], [2, 2, 1.0]], [[1, 1, 1.0]], [], [[1, 1, 0.9], [2, 1, 0.9]]):
        cpu.write_text(json.dumps(samples))
        with pytest.raises(ValueError):
            generator(cpu, plan, obs)
