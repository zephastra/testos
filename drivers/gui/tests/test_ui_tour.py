import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from testos_api import ai_routes as ai
from testos_cli.main import app
from testos_cli.ui_report import validate_previous, validate_replay
from testos_cli.ui_tour import (
    diagnosis_request,
    evaluate_replay,
    execute,
    signature,
    wait_for_signal,
)
from testos_gui.tour import Tour, fixtures, run_tour
from testos_kernel.ui_review import review
from typer.testing import CliRunner

browser = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires browser"
)


def plan(**changes: Any) -> Tour:
    raw = {
        "origin": "http://127.0.0.1",
        "pages": ["/", "/orders"],
        "toggles": [{"path": "/orders", "test_id": "filters"}],
        "pixels": True,
        "data_revision": "v1",
    }
    return Tour.model_validate({**raw, **changes})


@pytest.mark.parametrize(
    "change",
    [
        {"origin": "https://example.org"},
        {"pages": ["/", "/../orders"]},
        {"pages": ["/", "//orders"]},
        {"assets": ["/orders"]},
        {"pages": ["/", "/orders?key=text"]},
        {"toggles": [{"path": "/", "test_id": "*"}]},
        {"depth": 6},
        {"engines": ["unknown"]},
    ],
)
def test_reject_scope(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        plan(**change)


def test_plan_bound_to_approval(tmp_path: Path) -> None:
    p = tmp_path / "plan.json"
    p.write_text(plan().model_dump_json())
    args = ["ui-tour", "--plan", str(p)]
    out = CliRunner().invoke(app, args)
    assert out.exit_code == 0 and signature(plan(), False) in out.output
    for value in (signature(plan(), True), signature(plan(depth=0), False)):
        assert CliRunner().invoke(app, [*args, "--approve", value]).exit_code == 2


def test_ai_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    req = diagnosis_request(
        [{"key": "chromium-mobile-light-p1", "rule": "UI-008", "value": 36, "private": "PRIVATE"}]
    )
    assert "PRIVATE" not in json.dumps(req)
    called: list[str] = []
    monkeypatch.setattr(ai, "_permission", lambda *args: called.append("permission"))
    monkeypatch.setattr(ai, "provider_credentials", lambda *_: ({}, None))
    monkeypatch.setattr(ai, "_event", lambda *_: SimpleNamespace(model_copy=lambda **kw: kw))
    monkeypatch.setattr(ai, "reserve_diagnosis", lambda *_: called.append("quota"))

    def model(cfg: Any, key: Any, messages: Any) -> tuple[str, dict[str, str]]:
        called.append("model")
        assert "PRIVATE" not in str(messages)
        assert "metric-1" in messages[1]["content"]
        return json.dumps(
            {
                "findings": [
                    {"observation": "overflow", "hypothesis": "width", "evidence_ids": ["metric-1"]}
                ],
                "gaps": [],
                "next_checks": ["check width"],
            }
        ), {"model": "stub"}

    monkeypatch.setattr(ai, "completion", model)
    ctx: Any = SimpleNamespace(tenant_id="test")
    result = ai.diagnose_ui(ai.UIDiagnosis.model_validate(req), ctx)
    assert result["model"] == "stub" and called == ["permission", "quota", "model"]
    monkeypatch.setattr(
        ai,
        "completion",
        lambda *_: (
            '{"findings":[{"observation":"overflow",'
            '"hypothesis":"width","evidence_ids":["metric-2"]}],"gaps":[],"next_checks":["check"]}',
            {},
        ),
    )
    with pytest.raises(HTTPException, match="502"):
        ai.diagnose_ui(ai.UIDiagnosis.model_validate(req), ctx)
    req["items"][0]["url"] = "PRIVATE"
    with pytest.raises(ValueError):
        ai.UIDiagnosis.model_validate(req)


@browser
def test_three_versions(tmp_path: Path) -> None:
    spec = plan()
    base, clean, sha = execute(spec, tmp_path, "clean")
    assert clean["status"] == "OBSERVED"
    assert clean["coverage"]["verified"] == 1
    assert clean["runs"][0]["edges"][-1]["reason"] == "known"
    path, broken, h = execute(spec, tmp_path, "broken", base, sha)
    assert {f["rule"] for f in broken["findings"]} >= {"UI-008", "UI-002", "UI-009", "UI-015"}
    assert broken["coverage"]["failed"] == 1 and broken["status"] == "REVIEW"
    assert list(path.glob("*-diff.png"))
    old = validate_previous(path, h, signature(spec, True))
    assert json.loads((path / "agent.json").read_text())["report_sha256"] == h
    (path / "retest.request").write_text(h)
    assert wait_for_signal(path, h, 1)
    fixed_dir, fixed, _ = execute(spec, tmp_path, "fixed", base, sha, old)
    assert fixed["retest"] == "NOT_REPRODUCED_IN_SCOPE"
    assert fixed["original"] == broken["run_id"] and fixed_dir != path
    assert validate_previous(path, h, signature(spec, True)) == old
    assert evaluate_replay(old, {**fixed, "gaps": ["missing"]}) == "NOT_COMPARABLE"
    with pytest.raises(ValueError):
        validate_previous(path, "wrong", signature(spec, True))
    with pytest.raises(ValueError):
        validate_previous(path, h, signature(plan(depth=0), True))
    assert validate_replay(path, h, signature(spec, True)) == old
    key = broken["runs"][0]["nodes"][0]["key"]
    (path / f"{key}.png").write_bytes(b"bad")
    with pytest.raises(ValueError, match="digest"):
        validate_replay(path, h, signature(spec, True))
    next(base.glob("*.png")).write_bytes(b"bad")
    _, stale, _ = execute(spec, tmp_path, "fixed", base, sha)
    assert stale["status"] == "INCOMPLETE"


@browser
def test_exclusions_and_blocked_assets() -> None:
    spec = plan(depth=0, pixels=False, assets=[])
    html = fixtures(False)
    html["/"] += '<a href="/not-approved">private</a><img src="/not-approved">'
    runs, _ = asyncio.run(run_tour(spec, html))
    result = review(runs, 2)
    assert result["status"] == "INCOMPLETE"
    assert result["coverage"]["verified"] == 0
    assert [e["reason"] for e in runs[0]["edges"]] == ["depth_limit", "outside_plan"]
    assert runs[0]["unreached"] == [1]
    assert any(g["reason"] == "blocked_path" for g in result["gaps"])
    assert "not-approved" not in json.dumps(runs)
    gap = next(g for g in result["gaps"] if g["reason"] == "blocked_path")
    assert gap["resources"] == {"image": 1}


@browser
def test_blocked_scripts_are_counted_without_disclosing_urls() -> None:
    from testos_cli.ui_report import render

    html = fixtures(False)
    html["/"] += (
        '<script src="http://127.0.0.1:1/private-name?secret=PRIVATE_MARKER"></script>'
        '<script src="http://127.0.0.1:1/private-name2"></script>'
    )
    runs, _ = asyncio.run(run_tour(plan(pixels=False), html))
    report = {**review(runs, 2), "runs": runs}
    assert report["status"] == "INCOMPLETE"
    gaps = [g for g in report["gaps"] if g["reason"] == "blocked_origin"]
    assert gaps and all(g["resources"] == {"script": 2} for g in gaps)
    output = render(report)
    assert "脚本 × 2" in output
    for marker in ("PRIVATE_MARKER", "private-name"):
        assert marker not in json.dumps(report) and marker not in output
    for group in runs:
        for node in group["nodes"]:
            node.pop("blocked_resources", None)
    legacy = {**review(runs, 2), "runs": runs}
    assert legacy["status"] == "INCOMPLETE"
    assert "跨来源请求已拦截" in render(legacy)


@browser
def test_missing_engine_and_rules(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TESTOS_AXE_PATH", str(tmp_path / "missing"))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "engines"))
    runs, _ = asyncio.run(run_tour(plan(axe=True), fixtures(False)))
    assert runs[0]["unavailable"]
    assert review(runs, 2)["status"] == "INCOMPLETE"


@browser
def test_retest_signal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from testos_cli import ui_tour as cli

    spec = plan(pixels=False)
    path = tmp_path / "input.json"
    path.write_text(spec.model_dump_json())
    calls: list[str] = []

    async def runner(scope: Tour, mock: Any) -> Any:
        assert scope == spec and mock is None
        calls.append(signature(scope, False))
        return await run_tour(scope, fixtures(len(calls) == 1))

    def signal(folder: Path, sha: str, seconds: int) -> bool:
        message = json.loads((folder / "agent.json").read_text())
        assert message["status"] == "REVIEW"
        (folder / "retest.request").write_text(message["report_sha256"])
        return wait_for_signal(folder, sha, seconds)

    monkeypatch.setattr(cli, "run_tour", runner)
    monkeypatch.setattr(cli, "wait_for_signal", signal)
    result = CliRunner().invoke(
        app,
        [
            "ui-tour",
            "--plan",
            str(path),
            "--watch",
            "2",
            "--approve",
            signature(spec, False),
            "--evidence-dir",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert len(calls) == 2 and calls[0] == calls[1]
    assert "NOT_REPRODUCED_IN_SCOPE" in result.output
    assert len(list(tmp_path.glob("tour-*/tour.json"))) == 2


@browser
@pytest.mark.parametrize("cancel", [True, False])
def test_dialog(cancel: bool) -> None:
    block = 'oncancel="event.preventDefault()"' if cancel else ""
    html = f"""<!doctype html><button type="button" data-testid="show" aria-controls="detail"
      onclick="document.querySelector('dialog').showModal()">Show</button>
      <dialog id="detail" {block}>Hi</dialog><div aria-busy="true">Loading</div>"""
    spec = plan(
        pages=["/"], pixels=False, toggles=[dict(path="/", test_id="show", dialog_id="detail")]
    )
    runs, _ = asyncio.run(run_tour(spec, {"/": html}))
    output = review(runs, 1)
    rules = {f["rule"] for f in output["findings"]}
    assert ("UI-010" in rules) == cancel and "UI-013" in rules
    assert output["coverage"]["failed"] == int(cancel)
    assert output["coverage"]["verified"] == 1
    assert bool(output["gaps"]) == cancel
