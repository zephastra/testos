from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


class DriverError(Exception):
    pass


@dataclass(frozen=True)
class DriverContext:
    run_id: str
    step_index: int
    run_dir: Path
    step_dir: Path
    project_config: dict[str, Any]
    target: dict[str, Any]


@dataclass
class StepExecutionResult:
    passed: bool
    message: str = ""
    verifier_result: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    before_snapshot_path: str | None = None
    after_snapshot_path: str | None = None
    screenshot_path: str | None = None


class TestDriver(Protocol):
    platform: str

    async def start_session(self, config: dict[str, Any]) -> str: ...

    async def stop_session(self, session_id: str) -> None: ...

    async def get_snapshot(self, session_id: str) -> dict[str, Any]: ...

    async def execute_step(
        self,
        session_id: str,
        action: dict[str, Any],
        context: DriverContext,
    ) -> StepExecutionResult: ...

    async def collect_artifacts(self, session_id: str) -> list[dict[str, Any]]: ...
