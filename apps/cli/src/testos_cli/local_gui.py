"""Explicitly local execution: no server identity, queue, or remote Run records."""

import asyncio
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from testos_contracts import ExecutionStatus, GuiReport, GuiScenario, GuiStepRecord
from testos_evidence import FileSystemEvidenceStore
from testos_kernel.functional import decide_functional

from testos_gui.actions import action_type
from testos_gui.base import DriverContext, TestDriver
from testos_gui.web import WebPlaywrightDriver
from testos_gui.windows import WindowsUIADriver


async def run_gui(
    scenario: GuiScenario,
    *,
    scenario_dir: Path,
    evidence_dir: Path,
    timeout_seconds: float = 300,
    driver: TestDriver | None = None,
) -> GuiReport:
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    selected = driver or (
        WebPlaywrightDriver() if scenario.target["type"] == "web" else WindowsUIADriver()
    )
    run_id = f"gui-{uuid4().hex}"
    store = FileSystemEvidenceStore(evidence_dir)
    run_dir = store.root / run_id
    run_dir.mkdir(parents=True)
    artifacts = [
        store.write_text(
            run_id, "scenario.json", scenario.model_dump_json(indent=2), kind="scenario"
        )
    ]
    records: list[GuiStepRecord] = []
    assertions = 0
    failed = False
    error: str | None = None
    session_id: str | None = None
    try:
        async with asyncio.timeout(timeout_seconds):
            session_id = await selected.start_session(scenario.target)
            for index, action in enumerate(scenario.steps):
                kind = action_type(action)
                step_dir = run_dir / f"step-{index:04d}"
                step_dir.mkdir()
                context = DriverContext(
                    run_id, index, scenario_dir.resolve(), step_dir, {}, scenario.target
                )
                before = await selected.get_snapshot(session_id)
                artifacts.append(
                    store.write_text(
                        run_id,
                        f"{index:04d}-before.json",
                        json.dumps(before),
                        kind="snapshot",
                    )
                )
                result = await selected.execute_step(session_id, action, context)
                after = await selected.get_snapshot(session_id)
                artifacts.append(
                    store.write_text(
                        run_id,
                        f"{index:04d}-after.json",
                        json.dumps(after),
                        kind="snapshot",
                    )
                )
                if kind == "assert":
                    assertions += 1
                status: Literal["PASSED", "FAILED", "ERROR"] = (
                    "PASSED" if result.passed else ("FAILED" if kind == "assert" else "ERROR")
                )
                record = GuiStepRecord(
                    index=index,
                    action=kind,
                    status=status,
                    message=result.message,
                    verifier_result=result.verifier_result,
                )
                records.append(record)
                artifacts.append(
                    store.write_text(
                        run_id,
                        f"{index:04d}-result.json",
                        record.model_dump_json(indent=2),
                        kind="step-result",
                    )
                )
                for artifact in result.artifacts:
                    path = Path(artifact["path"]).resolve()
                    if not path.is_relative_to(step_dir.resolve()):
                        raise ValueError("driver artifact escapes step directory")
                    artifacts.append(
                        store.write_bytes(
                            run_id,
                            f"{index:04d}-{path.name}",
                            path.read_bytes(),
                            kind=str(artifact["type"]),
                        )
                    )
                if not result.passed:
                    if kind == "assert" and "error" not in result.verifier_result:
                        failed = True
                    else:
                        error = result.message or "GUI action failed"
                    break
    except Exception as exc:
        error = str(exc) or type(exc).__name__
    finally:
        if session_id is not None:
            try:
                await asyncio.wait_for(selected.stop_session(session_id), timeout=10)
            except Exception as exc:
                error = f"GUI cleanup failed: {exc}"
    verdict = decide_functional(assertions=assertions, failed=failed, execution_error=error)
    report = GuiReport(
        run_id=run_id,
        scenario_id=scenario.id,
        execution_status=ExecutionStatus.ERROR if error else ExecutionStatus.COMPLETED,
        validity=verdict.validity,
        outcome=verdict.outcome,
        release_decision=verdict.release_decision,
        reasons=list(verdict.reasons),
        steps=records,
        artifacts=artifacts,
    )
    store.write_text(run_id, "report.json", report.model_dump_json(indent=2), kind="report")
    return report
