import copy

import pytest
from testos_kernel.comparison import compare_reports


def sample(passed=True):
    spec = {
        "id": "scenario",
        "kind": "browser",
        "target_url": "https://example.test/",
        "environment": "test",
        "steps": [
            {
                "type": "assert",
                "assertion": {
                    "kind": "text_contains",
                    "locator": {"strategy": "css", "value": "h1"},
                    "text": "Ready",
                },
            }
        ],
        "data_policy": {"mode": "page_checks"},
    }
    report = {
        "run": {
            "id": "run",
            "environment": "test",
            "execution_status": "COMPLETED",
            "validity": "VALID",
            "outcome": "PASS" if passed else "FAIL",
            "release_decision": "RELEASE" if passed else "BLOCK",
            "execution_binding": {
                "driver_id": "playwright",
                "driver_version": "1",
                "engine_version": "1",
                "configuration_hash": "hash",
            },
        },
        "checks": [{"index": 1, "name": "text_contains", "passed": passed}],
        "observations": None,
    }
    return report, spec


def test_actual_check_changes_and_no_false_pass():
    a, spec = sample()
    b, _ = sample(False)
    result = compare_reports(a, b, spec, spec)
    assert result["gate"] == "BLOCK"
    assert result["checks"][0]["status"] == "REGRESSED"
    assert compare_reports(b, a, spec, spec)["checks"][0]["status"] == "RESOLVED"


@pytest.mark.parametrize(
    "change",
    [
        "missing_checks",
        "duplicate_checks",
        "invalid",
        "running",
        "weakened_assertion",
        "environment",
        "driver",
        "missing_binding",
        "cleanup",
    ],
)
def test_changes_and_missing_evidence_fail_closed(change):
    a, spec = sample()
    b = copy.deepcopy(a)
    other = copy.deepcopy(spec)
    if change == "missing_checks":
        b["checks"] = []
    if change == "duplicate_checks":
        b["checks"] *= 2
    if change == "invalid":
        b["run"]["validity"] = "INVALID"
    if change == "running":
        b["run"]["execution_status"] = "RUNNING"
    if change == "weakened_assertion":
        other["steps"][0]["assertion"]["text"] = ""
    if change == "environment":
        b["run"]["environment"] = "staging"
    if change == "driver":
        b["run"]["execution_binding"]["driver_version"] = "2"
    if change == "missing_binding":
        b["run"]["execution_binding"] = None
    if change == "cleanup":
        other["data_policy"]["mode"] = "isolated_reference"
    assert compare_reports(a, b, spec, other)["gate"] == "INCONCLUSIVE"


def test_missing_checks_on_failed_run_are_not_counted_as_passed():
    a, spec = sample()
    spec["steps"] *= 2
    b, _ = sample(False)
    a["checks"].append({"index": 2, "name": "text_contains", "passed": True})
    result = compare_reports(a, b, spec, spec)
    assert result["checks"][1]["status"] == "NOT_RUN"
    assert result["gate"] == "BLOCK"


def test_zero_baseline_metric_is_not_divided_and_deltas_are_descriptive():
    a, spec = sample()
    b = copy.deepcopy(a)
    a["observations"] = {"metrics": {"latency": 0}}
    b["observations"] = {"metrics": {"latency": 5}}
    metric = compare_reports(a, b, spec, spec)["metrics"][0]
    assert metric["delta"] == 5 and metric["relative_change"] is None


def test_release_comparison_lists_unexecuted_assertions_and_linked_rules():
    baseline, spec = sample()
    candidate, _ = sample(False)
    spec["steps"] *= 2
    # Even incomplete historical evidence must expose planned checks absent on both sides.
    candidate["traceability"] = {
        "snapshot": {
            "cases": [
                {
                    "content": {
                        "checks": [
                            {
                                "kind": "browser",
                                "step_index": 0,
                                "requirement": {
                                    "id": "checkout",
                                    "version": 2,
                                    "criterion_id": "total",
                                },
                            }
                        ]
                    }
                }
            ]
        }
    }
    result = compare_reports(baseline, candidate, spec, spec)
    assert result["checks"][0]["rules"] == ["checkout@2 / total"]
    assert result["checks"][1]["status"] == "NOT_RUN"
    assert result["gate"] == "INCONCLUSIVE"
