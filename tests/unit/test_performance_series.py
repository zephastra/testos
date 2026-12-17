from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from testos_api import regression_routes as routes
from testos_kernel.performance_series import compare_series


def series():
    spec = dict(
        kind="performance",
        id="orders",
        target="orders",
        environment="test",
        authorization="fixture",
        target_url="http://127.0.0.1:9001/work",
        stages=[dict(duration="4s", target=2)],
        repetition=dict(runs=2),
        slo=[dict(metric="http_req_duration", expression="p(95)<500")],
    )
    rows = []
    for i in range(4):
        metrics = {
            "http_req_duration.p95": 100 if i % 2 == 0 else 110,
            "http_req_failed.rate": 0 if i % 2 == 0 else 0.005,
        }
        binding = dict(
            driver_id="k6",
            driver_version="1",
            engine_version="1",
            engine_fingerprint="engine",
            configuration_hash="hash",
            node_id="node",
        )
        run = dict(
            id=str(i),
            execution_status="COMPLETED",
            validity="VALID",
            outcome="PASS",
            release_decision="RELEASE",
            execution_binding=binding,
            environment="test",
            started_at=f"2026-12-16T00:0{i}:00Z",
            finished_at=f"2026-12-16T00:0{i}:05Z",
        )
        rows.append(
            dict(
                version="ab"[i % 2] * 40,
                spec=deepcopy(spec),
                deployment="VERIFIED",
                report=dict(run=run, observations=dict(metrics=metrics)),
            )
        )
    return spec, rows


def test_thresholds():
    spec, rows = series()
    assert compare_series(spec, rows)["gate"] == "PASS"
    rows[3]["report"]["observations"]["metrics"]["http_req_duration.p95"] = 111
    rows[3]["report"]["observations"]["metrics"]["http_req_failed.rate"] = 0.006
    report = compare_series(spec, rows)
    assert report["gate"] == "BLOCK"
    assert len(report["regressions"]) == 2
    assert report["metrics"][0]["after"] == 110.5


def test_single_failure_not_averaged_away():
    spec, rows = series()
    rows[1]["report"]["run"].update(outcome="FAIL", release_decision="BLOCK")
    result = compare_series(spec, rows)
    assert result["gate"] == "BLOCK" and result["failed_runs"] == ["1"]
    rows[0]["report"]["run"].update(outcome="FAIL", release_decision="BLOCK")
    assert compare_series(spec, rows)["gate"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "invalid",
        "load",
        "duplicate",
        "overlap",
        "node",
        "same",
        "version",
        "proof",
        "short",
        "dataset",
        "zero",
        "control",
        "nan",
        "unassessed",
    ],
)
def test_fail_closed(case):
    spec, rows = series()
    r = rows[-1]
    run = r["report"]["run"]
    metrics = r["report"]["observations"]["metrics"]
    if case == "missing":
        metrics.clear()
    if case == "nan":
        metrics["http_req_duration.p95"] = float("nan")
    if case == "invalid":
        run["validity"] = "INVALID"
    if case == "load":
        r["spec"]["stages"][0]["target"] = 3
    if case == "duplicate":
        run["id"] = "1"
    if case == "overlap":
        run["started_at"] = rows[2]["report"]["run"]["started_at"]
    if case == "node":
        run["execution_binding"]["node_id"] = "different"
    if case == "same":
        rows[1]["version"] = r["version"] = rows[0]["version"]
    if case == "version":
        r["version"] = "c" * 40
    if case == "proof":
        r["deployment"] = "MISSING"
    if case == "short":
        rows.pop()
    if case == "dataset":
        run["dataset_version"] = "changed"
    if case == "unassessed":
        run["outcome"] = "NOT_ASSESSED"
    if case == "control":
        r["deployment"] = "LOCAL_FIXTURE"
    if case == "zero":
        for row in rows[::2]:
            row["report"]["observations"]["metrics"]["http_req_duration.p95"] = 0
    result = compare_series(spec, rows)
    assert not result["comparable"] and result["gate"] == "INCONCLUSIVE"
    assert result["warnings"]


def test_server_derives_order_and_checks_anchor(monkeypatch):
    spec, rows = series()
    history = [
        dict(run_id=str(i), commit_sha=r["version"], baseline_run_id="0")
        for i, r in enumerate(rows)
    ]
    monkeypatch.setattr(
        routes,
        "_load_regression",
        lambda *_: dict(content=dict(scenario=spec), baseline_run_id="0"),
    )
    monkeypatch.setattr(routes, "list_executions", lambda *_: history[::-1])
    monkeypatch.setattr(routes, "read_report", lambda rid, _: rows[int(rid)]["report"])
    monkeypatch.setattr(routes, "_spec", lambda *_: spec)
    monkeypatch.setattr(routes, "deployment_status", lambda *_: "VERIFIED")
    request = routes.SeriesInput(repository="repo", baseline_run_id="0")
    ctx = SimpleNamespace(tenant_id="fixture")
    assert routes.performance_comparison("r", request, ctx)["gate"] == "PASS"
    history[2]["baseline_run_id"] = "other"
    with pytest.raises(HTTPException) as exc:
        routes.performance_comparison("r", request, ctx)
    assert exc.value.status_code == 409


def test_optional_analysis_only_sends_numeric_summary(monkeypatch):
    from testos_api import ai_routes as ai

    spec, rows = series()
    rows[1]["report"]["observations"]["metrics"]["http_req_duration.p95"] = 200
    result = compare_series(spec, rows)
    monkeypatch.setattr(ai, "performance_comparison", lambda *_: result)

    def intercept(run, lang, ctx, evidence, *, series):
        assert series and run == "anchor"
        assert evidence["metric-1"]["status"] == "REGRESSION"
        assert set(evidence["metric-1"]) == {"before", "after", "change", "mode", "limit", "status"}
        return "ok"

    monkeypatch.setattr(ai, "_diagnose_evidence", intercept)
    req = ai.SeriesDiagnosis(repository="private", baseline_run_id="anchor")
    assert ai.diagnose_performance("reg", req, SimpleNamespace()) == "ok"
    result["comparable"] = False
    with pytest.raises(HTTPException):
        ai.diagnose_performance("reg", req, SimpleNamespace())


def test_machine_scope_rejected():
    from testos_api.integration_routes import machine_series

    req = routes.SeriesInput(repository="repo", baseline_run_id="anchor")
    with pytest.raises(HTTPException) as exc:
        machine_series("other", req, (None, {"regression_ids": ["approved"]}))
    assert exc.value.status_code == 403
