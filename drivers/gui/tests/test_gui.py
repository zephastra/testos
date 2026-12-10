import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from testos_cli.local_gui import run_gui
from testos_contracts import GuiScenario, Outcome, ReleaseDecision, Validity
from testos_evidence import FileSystemEvidenceStore
from testos_gui.base import DriverContext, StepExecutionResult
from testos_gui.verifiers import verify_file_assertion


def scenario(steps: list[dict[str, Any]] | None = None) -> GuiScenario:
    return GuiScenario(
        id="gui-test",
        target={"type": "web"},
        steps=steps
        or [
            {"type": "assert", "assertion": {"kind": "visible"}},
        ],
    )


class FakeDriver:
    platform = "web"

    def __init__(self, *, passed: bool = True, cleanup_error: bool = False) -> None:
        self.passed = passed
        self.cleanup_error = cleanup_error
        self.closed = False
        self.calls = 0

    async def start_session(self, config: dict[str, Any]) -> str:
        return "test-session"

    async def stop_session(self, session_id: str) -> None:
        self.closed = True
        if self.cleanup_error:
            raise RuntimeError("injected cleanup failure")

    async def get_snapshot(self, session_id: str) -> dict[str, Any]:
        return {"url": "about:blank"}

    async def execute_step(
        self,
        session_id: str,
        action: dict[str, Any],
        context: DriverContext,
    ) -> StepExecutionResult:
        self.calls += 1
        return StepExecutionResult(self.passed, "test result")

    async def collect_artifacts(self, session_id: str) -> list[dict[str, Any]]:
        return []


def test_success_preserves_snapshots_and_hashes(tmp_path: Path) -> None:
    driver = FakeDriver()
    report = asyncio.run(
        run_gui(
            scenario(), scenario_dir=tmp_path, evidence_dir=tmp_path / "evidence", driver=driver
        )
    )
    assert report.outcome == Outcome.PASS
    assert driver.closed
    assert sum(a.kind == "snapshot" for a in report.artifacts) == 2
    store = FileSystemEvidenceStore(tmp_path / "evidence")
    assert all(store.verify(a) for a in report.artifacts)
    persisted = json.loads((store.root / report.run_id / "report.json").read_text())
    assert persisted["artifacts"][0]["sha256"] == report.artifacts[0].sha256


def test_failed_assertion_blocks_and_stops(tmp_path: Path) -> None:
    step = {"type": "assert", "assertion": {"kind": "visible"}}
    driver = FakeDriver(passed=False)
    report = asyncio.run(
        run_gui(
            scenario([step, step]),
            scenario_dir=tmp_path,
            evidence_dir=tmp_path / "evidence",
            driver=driver,
        )
    )
    assert report.validity == Validity.VALID
    assert report.outcome == Outcome.FAIL
    assert report.release_decision == ReleaseDecision.BLOCK
    assert driver.calls == 1
    assert driver.closed


@pytest.mark.parametrize("cleanup_error", [False, True])
def test_action_or_cleanup_error_is_not_product_failure(
    tmp_path: Path,
    cleanup_error: bool,
) -> None:
    driver = FakeDriver(passed=cleanup_error, cleanup_error=cleanup_error)
    report = asyncio.run(
        run_gui(
            scenario(
                [
                    {"type": "open", "url": "about:blank"},
                    {"type": "assert", "assertion": {"kind": "visible"}},
                ]
            ),
            scenario_dir=tmp_path,
            evidence_dir=tmp_path / "evidence",
            driver=driver,
        )
    )
    assert report.validity == Validity.INVALID
    assert report.outcome == Outcome.NOT_ASSESSED
    assert report.release_decision == ReleaseDecision.UNDECIDED


def test_timeout_cleans_up(tmp_path: Path) -> None:
    class SlowDriver(FakeDriver):
        async def get_snapshot(self, session_id: str) -> dict[str, Any]:
            await asyncio.sleep(10)
            return {}

    driver = SlowDriver()
    report = asyncio.run(
        run_gui(
            scenario(),
            scenario_dir=tmp_path,
            evidence_dir=tmp_path / "evidence",
            driver=driver,
            timeout_seconds=0.01,
        )
    )
    assert driver.closed
    assert report.outcome == Outcome.NOT_ASSESSED
    assert "TimeoutError" in report.reasons


@pytest.mark.parametrize("name", ["../escape", "a/b", "a\\b", "C:escape"])
def test_unsafe_screenshot_names_are_rejected(name: str) -> None:
    with pytest.raises(ValidationError):
        scenario(
            [
                {"type": "screenshot", "name": name},
                {"type": "assert", "assertion": {"kind": "visible"}},
            ]
        )


def test_no_assertions_cannot_pass() -> None:
    with pytest.raises(ValidationError):
        scenario([{"type": "screenshot"}])


def test_screenshot_failure_is_execution_error(tmp_path: Path, monkeypatch: Any) -> None:
    from testos_gui.windows import WindowsUIADriver

    driver = WindowsUIADriver()
    driver._sessions["test"] = {}

    def fail(path: Path) -> str:
        raise OSError("injected screenshot error")

    monkeypatch.setattr(driver, "_screenshot", fail)
    result = asyncio.run(
        driver.execute_step(
            "test",
            {"type": "screenshot"},
            DriverContext("run", 0, tmp_path, tmp_path, {}, {}),
        )
    )
    assert not result.passed
    assert "error" in result.verifier_result
    assert not list(tmp_path.glob("*.txt"))


def test_invalid_json_is_failed_assertion(tmp_path: Path) -> None:
    (tmp_path / "invalid.json").write_text("{invalid")
    result = verify_file_assertion(
        {"kind": "json_parseable", "path": "invalid.json"},
        root=tmp_path,
    )
    assert not result["passed"]
    assert "error" not in result


@pytest.mark.parametrize(
    "content,passed",
    [
        ("name,value\na,1\n", True),
        ("name,value\na\n", False),
        ('name,value\n"unterminated', False),
        ("", False),
    ],
)
def test_csv_is_actually_parsed(tmp_path: Path, content: str, passed: bool) -> None:
    (tmp_path / "data.csv").write_text(content)
    result = verify_file_assertion({"kind": "csv_parseable", "path": "data.csv"}, root=tmp_path)
    assert result["passed"] is passed


def test_file_assertions_cannot_escape_root(tmp_path: Path) -> None:
    result = verify_file_assertion({"kind": "file_exists", "path": "../outside"}, root=tmp_path)
    assert not result["passed"]
    assert "escapes" in result["error"]


def test_cli_requires_local_execution_flag(tmp_path: Path) -> None:
    from testos_cli.main import app
    from typer.testing import CliRunner

    file = tmp_path / "scenario.json"
    file.write_text(scenario().model_dump_json())
    result = CliRunner().invoke(
        app, ["gui-run", str(file)], env={"NO_COLOR": "1", "COLUMNS": "120"}
    )
    assert result.exit_code != 0
    assert "GUI execution requires --allow-local-execution" in result.output
    assert not (tmp_path / "evidence").exists()
