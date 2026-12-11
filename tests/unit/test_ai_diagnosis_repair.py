import json

import pytest
from testos_api.diagnosis import evidence_index, parse_diagnosis
from testos_api.repair import LocatorChange, candidate_revision
from testos_contracts import BrowserScenario
from testos_storage import scenario_hash


def test_diagnosis_only_sends_structured_evidence_and_checks_citations() -> None:
    report = {
        "summary": {"execution_status": "ERROR", "validity": "INVALID", "outcome": "NOT_ASSESSED"},
        "details": {"steps": [{
            "index": 1,
            "action": "wait_for",
            "passed": False,
            "message": "private server response",
            "details": {
                "screenshot_path": r"private\failure.png",
                "locator": "private locator",
                "error": (
                    'Locator.wait_for: Timeout 1500ms exceeded.\nCall log:\n'
                    '  - waiting for get_by_test_id("private locator") to be visible\n'
                ),
            },
        }]},
        "checks": [],
        "artifacts": [{"path": "private/failure.png", "kind": "screenshot"}],
        "observations": {"metrics": {"http_req_duration.p95": 200}},
    }
    evidence = evidence_index(report)
    assert set(evidence) == {"run", "step-1", "artifact-0", "metric-0"}
    assert "private" not in json.dumps(evidence)
    assert evidence["step-1"]["timeout_ms"] == 1500
    assert evidence["step-1"]["error_code"] == "locator_wait_timeout"
    assert evidence["step-1"]["expected_state"] == "visible"
    assert evidence["artifact-0"]["recorded_in_report"] is True
    assert evidence["artifact-0"]["image_sent_to_model"] is False
    answer = {
        "findings": [{
            "observation": "Wait did not complete.",
            "hypothesis": "Page elements may have changed.",
            "evidence_ids": ["step-1", "artifact-0"],
        }],
        "gaps": ["Page image not inspected"],
        "next_checks": ["Review the failed step"],
    }
    parse_diagnosis(json.dumps(answer), evidence)
    answer["findings"][0]["evidence_ids"].append("step-99")
    with pytest.raises(ValueError, match="outside this run"):
        parse_diagnosis(json.dumps(answer), evidence)


def test_wait_repair_preserves_assertion_and_source_plan() -> None:
    scenario = BrowserScenario.model_validate({
        "id": "sample",
        "target": "test",
        "environment": "local",
        "authorization": "test",
        "target_url": "http://localhost:9001/work",
        "steps": [
            {"type": "wait_for", "condition": {
                "kind": "visible", "locator": {"strategy": "testid", "value": "old-result"},
            }, "timeoutMs": 3000},
            {"type": "assert", "assertion": {"kind": "text_contains", "text": "Ready"}},
        ],
    })
    report = {
        "run": {
            "id": "source",
            "config_hash": scenario_hash(scenario),
            "execution_status": "ERROR",
        },
        "details": {"steps": [{"index": 1, "passed": False, "action": "wait_for"}]},
    }
    change = LocatorChange(step=1, test_id="current-result")
    candidate, diff = candidate_revision(scenario, change, report)
    assert candidate.id != scenario.id
    assert diff["digest"] == scenario_hash(candidate)
    assert scenario.steps[0]["condition"]["locator"]["value"] == "old-result"
    assert candidate.steps[0]["condition"]["locator"]["value"] == "current-result"
    assert candidate.steps[0]["timeoutMs"] == 3000
    assert candidate.steps[1:] == scenario.steps[1:]
    assert candidate.target_url == scenario.target_url
    with pytest.raises(ValueError, match="可见"):
        candidate_revision(scenario, LocatorChange(step=2, test_id="unsafe"), report)
    report["run"]["config_hash"] = "different"
    with pytest.raises(ValueError, match="版本"):
        candidate_revision(scenario, change, report)
