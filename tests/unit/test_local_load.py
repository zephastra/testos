from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest
from testos_cli import local_load as load
from testos_contracts import RunObservations
from testos_driver_sdk import DriverContext
from testos_k6.runner import K6Runner

URL = "http://127.0.0.1:9042/status"


@pytest.mark.parametrize("kind", ["steady", "step", "spike", "stress", "soak"])
def test_profile_bounds_and_window(kind):
    for peak in (2, 3, 4, 5):
        plan = load.build(URL, "ok", kind, peak, 6, None)
        assert max(s.target for s in plan.stages) == peak
        assert plan.steady_state_seconds == 6
        assert plan.driver_options["min_participating_vus"] == peak
        assert plan.measurement.min_samples == peak * 2
        assert len(plan.slo) == 1 and plan.slo[0].metric == "workflow_failed"
        end = plan.measurement.start_after_seconds + 6
        assert plan.total_duration_seconds == end + (
            4 if kind in {"step", "spike", "stress"} else 0
        )


@pytest.mark.parametrize(
    "kind,users,sec",
    [
        ("step", 1, 5),
        ("spike", 0, 4),
        ("stress", 6, 4),
        ("steady", 1, 31),
        ("soak", 1, 1801),
        ("external", 1, 4),
        ("steady", True, 4),
        ("steady", 1, 3),
    ],
)
def test_refuse_invalid_profiles(kind, users, sec):
    with pytest.raises(ValueError):
        load.build(URL, "ready", kind, users, sec, None)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:80/",
        "http://127.0.0.1:9000/../status",
        URL + "?private",
        URL + "#fragment",
        "http://outside.invalid:9001/",
        URL + "/./x",
    ],
)
def test_scope(url):
    with pytest.raises(ValueError):
        load.build(url, "ok", "steady", 1, 6, None)


def sample():
    return RunObservations(
        run_id="local",
        request_count=4,
        generator_cpu_max=0.12,
        steady_state_seconds=4,
        metrics={
            "workflow_completed.count": 4,
            "workflow_participating_vus.count": 2,
            "operation_probe.count": 4,
            "workflow_failed.rate": 0,
            "operation_probe.p95": 12,
            "http_req_failed.rate": 0,
            "http_req_duration.p95": 12,
            "operation_probe.rate": 0,
        },
    )


@pytest.mark.parametrize(
    "entry",
    [
        "workflow_completed.count",
        "workflow_participating_vus.count",
        "operation_probe.count",
        "workflow_failed.rate",
        "http_req_failed.rate",
        "operation_probe.p95",
        "http_req_duration.p95",
    ],
)
def test_missing_never_passes(entry):
    obs = sample()
    del obs.metrics[entry]
    plan = load.build(URL, "ok", "steady", 2, 4, 200)
    assert load.assess(plan, obs)["gate"] == "INCONCLUSIVE"


def test_marker_independent_of_latency():
    obs = sample()
    plan = load.build(URL, "ok", "steady", 2, 4, None)
    assert load.assess(plan, obs)["performance"] == "NOT_ASSESSED"
    obs.metrics["workflow_failed.rate"] = 0.25
    obs.metrics["operation_probe.rate"] = 0.25
    assert load.assess(plan, obs)["gate"] == "BLOCK"
    obs.metrics["workflow_completed.count"] = 5
    assert load.assess(plan, obs)["validity"] == "INVALID"


def test_abort_cleans_child_even_when_interrupted(tmp_path, monkeypatch):
    class Child:
        dead = False

        def terminate(self):
            self.dead = True

        def poll(self):
            return 1 if self.dead else None

        def wait(self, timeout):
            assert self.dead

    class Stop(Event):
        def is_set(self):
            raise KeyboardInterrupt

    child = Child()
    monkeypatch.setattr("testos_k6.runner.subprocess.Popen", lambda *a, **kw: child)
    context = DriverContext("run", Path(tmp_path), datetime.now(UTC) + timedelta(seconds=5), Stop())
    with pytest.raises(KeyboardInterrupt):
        K6Runner("k6", isolated=True).run(context, load.build(URL, "ok", "steady", 1, 5, None), "")
    assert child.dead


def test_conflicting_observations():
    plan = load.build(URL, "ok", "steady", 2, 4, 200)
    for key, value in [("http_req_failed.rate", 0.5), ("http_req_duration.p95", 950)]:
        obs = sample()
        obs.metrics[key] = value
        assert load.assess(plan, obs)["gate"] == "INCONCLUSIVE"


def test_storage_guard(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(load.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024))
    guard = load.LoadGuard(tmp_path)
    assert guard.is_set() and guard.reason


def test_compare_requires_matching_independent_measurements():
    from testos_cli.load_history import delta

    row = dict(
        id="a",
        plan="a",
        validity="VALID",
        started="2026-12-20T00:00:00Z",
        finished="2026-12-20T00:00:10Z",
        p95_ms=20,
        failure_rate=0,
    )
    after = dict(
        row,
        id="b",
        started="2026-12-20T00:01:00Z",
        finished="2026-12-20T00:01:10Z",
        p95_ms=40,
        failure_rate=0.125,
    )
    diff = delta(row, after)
    assert diff["p95_change_ms"] == 20 and diff["failure_change_pp"] == 12.5
    assert diff["release"] == "UNDECIDED"
    for change in (
        dict(id="a"),
        dict(plan="b"),
        dict(validity="INVALID"),
        dict(started=row["started"]),
    ):
        with pytest.raises(ValueError):
            delta(row, dict(after, **change))
    with pytest.raises(ValueError):
        delta(after, row)
