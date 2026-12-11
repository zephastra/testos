import math
import re
from pathlib import PurePath
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, max_length=500)]
Citation = Annotated[str, Field(pattern=r"^(run|step-[0-9]+|metric-[0-9]+|artifact-[0-9]+)$")]
_WAIT_TIMEOUT = re.compile(r"^Locator\.wait_for: Timeout ([0-9]{1,7})ms exceeded\.")
_WAIT_STATE = re.compile(r" to be (visible|hidden)(?:\r?\n|$)")
_SAFE_ACTIONS = {"open", "click", "type", "press", "select", "wait_for", "assert", "screenshot"}
_SAFE_METRIC = re.compile(
    r"^(http_req_duration|http_req_failed|http_reqs|iterations|workflow_failed|workflow_completed"
    r"|operation_[a-z][a-z0-9_-]{0,31}(?:_failed|_http_failed|_assertion_failed|_duration)?)"
    r"\.[a-z0-9_]+$"
)


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation: Text
    hypothesis: Text
    evidence_ids: list[Citation] = Field(min_length=1, max_length=8)


class Diagnosis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[Finding] = Field(max_length=5)
    gaps: list[Text] = Field(max_length=5)
    next_checks: list[Text] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def require_observation_or_gap(self) -> "Diagnosis":
        if not (self.findings or self.gaps):
            raise ValueError("diagnosis needs an observation or an evidence gap")
        return self


class DiagnosisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["zh", "en"] = "zh"


def _screenshot_name(path: object) -> str:
    return PurePath(str(path).replace("\\", "/")).name if path else ""


def evidence_index(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    # Allowlist structured metadata. URLs, selector strings, messages, raw log
    # contents, paths, and image contents are not sent to the provider.
    summary = report["summary"]
    evidence: dict[str, dict[str, Any]] = {
        "run": {key: summary[key] for key in ("execution_status", "validity", "outcome")}
    }
    if "out-of-scope browser request blocked" in summary.get("reasons", []):
        evidence["run"]["error_code"] = "browser_request_blocked"

    screenshots = {
        _screenshot_name(artifact.get("path")): index
        for index, artifact in enumerate(report["artifacts"][:100])
        if artifact.get("kind") == "screenshot"
    }
    step_records = (report["details"].get("steps") or []) + report["checks"]
    for record in step_records[:200]:
        index = record.get("index")
        if type(index) is not int or index < 0 or record.get("passed") is not False:
            continue
        step_id = f"step-{index}"
        action = record.get("action") or record.get("kind")
        step = evidence.setdefault(step_id, {"index": index, "passed": False})
        if isinstance(action, str) and action in _SAFE_ACTIONS:
            step["action"] = action
        details = record.get("details") or {}
        if action == "wait_for":
            error = details.get("error") or record.get("message")
            if isinstance(error, str) and (timeout := _WAIT_TIMEOUT.match(error)):
                step["error_code"] = "locator_wait_timeout"
                step["timeout_ms"] = int(timeout[1])
                # Extract fixed labels only. The locator value and full log stay local.
                state = _WAIT_STATE.search(error)
                if state:
                    step["expected_state"] = state[1]
                if "waiting for get_by_test_id(" in error:
                    step["locator_strategy"] = "test_id"
        screenshot = _screenshot_name(details.get("screenshot_path"))
        if screenshot in screenshots:
            artifact_index = screenshots[screenshot]
            artifact_id = f"artifact-{artifact_index}"
            evidence[artifact_id] = {
                "kind": "screenshot",
                "step": index,
                "recorded_in_report": True,
                "image_sent_to_model": False,
            }

    metrics = (report["observations"] or {}).get("metrics", {})
    for index, (name, value) in enumerate(sorted(metrics.items())[:50]):
        if _SAFE_METRIC.fullmatch(name) and type(value) in (int, float) and math.isfinite(value):
            evidence[f"metric-{index}"] = {"name": name, "value": value}
    return evidence


def parse_diagnosis(content: str, evidence: dict[str, dict[str, Any]]) -> Diagnosis:
    result = Diagnosis.model_validate_json(content)
    if any(ref not in evidence for finding in result.findings for ref in finding.evidence_ids):
        raise ValueError("diagnosis cites evidence outside this run")
    return result
