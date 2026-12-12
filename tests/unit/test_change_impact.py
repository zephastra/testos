from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from testos_api.impact import CompareInput, changed_files
from testos_contracts import TestAsset as Asset
from testos_contracts.traceability import CodeScope
from testos_kernel.impact import impact

HEAD = "b" * 40
BASE = "a" * 40
REPO = "team/shop"
REF = {"id": "checkout", "version": 1, "criterion_id": "latency"}
CHECK = {"requirement": REF, "metric": "http_req_duration", "expression": "p(95)<500"}


def asset(kind: str, identifier: str, content: dict[str, Any]) -> Asset:
    return Asset.model_validate(
        dict(
            kind=kind,
            id=identifier,
            version=1,
            tenant_id="tenant",
            owner_principal_id="reviewer",
            created_at=datetime.now(UTC),
            content={"title": identifier, "id": identifier, **content},
        )
    )


def project(mode: str = "ok", paths: set[str] | None = None) -> dict[str, Any]:
    rule = asset(
        "requirement",
        "checkout",
        dict(
            description="Order lookup",
            confirmed=mode != "draft",
            source_ref="contract",
            source_version="2",
            criteria=[{"id": "latency", "description": "p95 below 500ms"}],
            code_scope={"repository": REPO, "paths": ["src/orders/", "price.py"]},
        ),
    )
    case = asset(
        "test_case", "speed", dict(steps=["query"], expected_result="fast", checks=[CHECK])
    )
    regression = {
        "id": "r",
        "content": {
            "title": "orders",
            "trace_snapshot": {
                "requirements": [{"id": "checkout", "version": 1}],
                "cases": [{"id": "speed", "version": 1}],
            },
        },
    }
    result = {
        "deployment": {"unverified": "MISSING", "mismatch": "MISMATCH"}.get(mode, "VERIFIED"),
        "execution": {
            "run_id": "run",
            "commit_sha": BASE if mode == "wrong" else HEAD,
            "baseline_run_id": None if mode == "baseline" else "before",
        },
        "comparison": {"comparable": True, "gate": "PASS", "warnings": []},
        "report": {
            "run": {
                "id": "run",
                "execution_status": "COMPLETED",
                "validity": "INVALID" if mode == "invalid" else "VALID",
                "outcome": "FAIL" if mode == "failure" else "PASS",
            },
            "traceability": {
                "run_id": "run",
                "results": []
                if mode == "missing"
                else [
                    {
                        **CHECK,
                        "case_id": "speed",
                        "case_version": 1,
                        "validity": "VALID",
                        "outcome": "PASS",
                    }
                ],
            },
        },
    }
    if mode == "stale":
        rule.version = 2
    if mode == "case":
        case.version = 2
    return impact(
        REPO,
        HEAD,
        {"src/orders/find.py"} if paths is None else paths,
        [rule],
        [case],
        [regression],
        lambda _: None if mode == "pending" else result,
    )


@pytest.mark.parametrize(
    "mode", ["wrong", "draft", "baseline", "stale", "case", "invalid", "missing", "pending"]
)
def test_missing_or_unrelated_evidence_never_passes(mode: str) -> None:
    assert project(mode)["gate"] == "INCONCLUSIVE"


def test_file_boundaries_and_failures() -> None:
    assert project()["gate"] == "PASS"
    assert project("unverified")["gate"] == "INCONCLUSIVE"
    assert project("mismatch")["gate"] == "BLOCK"
    assert project(paths=set())["gate"] == "INCONCLUSIVE"
    data = project(paths={"price.py", "price.pyx", "src/orders2/find.py"})
    assert data["gate"] == "INCONCLUSIVE"
    assert data["unmapped"] == ["price.pyx", "src/orders2/find.py"]
    assert data["rules"][0]["files"] == ["price.py"]
    assert project("failure", {"price.py", "other"})["gate"] == "BLOCK"


@pytest.mark.parametrize("path", ["../foo", "/root", "src/*", "./x", "a//b", "a\\b"])
def test_path_validation(path: str) -> None:
    with pytest.raises(ValidationError):
        CodeScope(repository=REPO, paths=[path])


def test_github_renames_and_partial_comparisons(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import nullcontext

    import httpx

    query = CompareInput(repository=REPO, base=BASE, head=HEAD)
    files = [
        {"status": "renamed", "filename": "next", "previous_filename": "prior", "patch": "private"}
    ]

    def response(*args: Any, **kwargs: Any) -> Any:
        return nullcontext(
            httpx.Response(
                200,
                request=httpx.Request("GET", args[1]),
                json={"merge_base_commit": {"sha": BASE}, "status": "ahead", "files": files},
            )
        )

    monkeypatch.setattr(httpx, "stream", response)
    assert changed_files(query) == [{"status": "renamed", "path": "next", "previous": "prior"}]
    files *= 300
    with pytest.raises(HTTPException):
        changed_files(query)
