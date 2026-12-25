import asyncio
import os
import platform
import subprocess
from pathlib import Path
from typing import Any

from testos_contracts.ui_state import ToggleObservation

from .actions import action_type
from .base import DriverContext, DriverError, StepExecutionResult
from .verifiers import verify_file_assertion


class WindowsUIADriver:
    platform = "windows"

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}
        self._counter = 0

    async def start_session(self, config: dict[str, Any]) -> str:
        if platform.system().lower() != "windows":
            raise DriverError("Windows UI driver can only run on Windows.")

        self._counter += 1
        session_id = f"windows_{self._counter}"
        self._sessions[session_id] = {"config": config, "process": None, "app": None}
        return session_id

    async def stop_session(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        process = session.get("process") if session else None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                await asyncio.to_thread(process.wait, timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                await asyncio.to_thread(process.wait, timeout=5)

    @staticmethod
    def check_owned_checkbox(parent: int, control_id: int) -> ToggleObservation:
        """Run inside an isolated native test host, only against its own process."""
        from .native_toggle import exercise_owned_checkbox

        return exercise_owned_checkbox(os.getpid(), parent, control_id)

    async def get_snapshot(self, session_id: str) -> dict[str, Any]:
        self._session(session_id)
        try:
            from pywinauto import Desktop

            windows = []
            for window in Desktop(backend="uia").windows()[:20]:
                try:
                    windows.append({"title": window.window_text(), "class": window.class_name()})
                except Exception:
                    continue
            return {"windows": windows}
        except Exception as exc:
            raise DriverError(f"Windows snapshot failed: {exc}") from exc

    async def execute_step(
        self,
        session_id: str,
        action: dict[str, Any],
        context: DriverContext,
    ) -> StepExecutionResult:
        session = self._session(session_id)
        kind = action_type(action)

        try:
            if kind == "launch_app":
                if session["process"] is not None:
                    raise DriverError("Only one owned application per session is supported.")
                app_path = str(action.get("app") or context.target.get("app") or "")
                if not app_path:
                    raise DriverError("launch_app action requires app.")
                args = [str(arg) for arg in action.get("args", [])]
                session["process"] = subprocess.Popen([app_path, *args])
                await asyncio.sleep(float(action.get("startupWaitSeconds", 1.0)))
                return StepExecutionResult(
                    True, f"Launched {app_path}.", {"kind": kind, "passed": True}
                )

            if kind == "connect_window":
                app = self._require_pywinauto_app()
                title = str(action.get("title") or context.target.get("windowTitle") or ".*")
                connected = app.connect(title_re=title)
                session["app"] = connected
                return StepExecutionResult(
                    True, f"Connected to window {title}.", {"kind": kind, "passed": True}
                )

            if kind == "click":
                locator = action["locator"]
                if locator.get("strategy") == "coordinate":
                    self._click_coordinate(locator)
                else:
                    element = self._resolve_element(session, locator, context.target)
                    element.click_input()
                return StepExecutionResult(True, "Clicked control.", {"kind": kind, "passed": True})

            if kind == "type":
                from pywinauto.keyboard import send_keys

                send_keys(str(action.get("text", "")), with_spaces=True, pause=0.01)
                return StepExecutionResult(True, "Typed text.", {"kind": kind, "passed": True})

            if kind == "press":
                from pywinauto.keyboard import send_keys

                send_keys(str(action.get("keys", "")), pause=0.01)
                return StepExecutionResult(True, "Pressed keys.", {"kind": kind, "passed": True})

            if kind == "assert":
                result = self._verify(
                    session, action.get("assertion") or {}, context.target, context.run_dir
                )
                return StepExecutionResult(
                    bool(result.get("passed")), result.get("message", ""), result
                )

            if kind == "screenshot":
                path = context.step_dir / f"{action.get('name') or 'screenshot'}.png"
                actual_path = self._screenshot(path)
                return StepExecutionResult(
                    True,
                    "Screenshot captured.",
                    {"kind": kind, "passed": True},
                    artifacts=[
                        {
                            "type": "screenshot",
                            "path": actual_path,
                            "metadata": {"stepIndex": context.step_index},
                        }
                    ],
                    screenshot_path=actual_path,
                )

            raise DriverError(f"Unsupported Windows action '{kind}'.")
        except Exception as exc:
            return StepExecutionResult(
                False, str(exc), {"kind": kind, "passed": False, "error": str(exc)}
            )

    async def collect_artifacts(self, session_id: str) -> list[dict[str, Any]]:
        self._session(session_id)
        return []

    def _session(self, session_id: str) -> dict[str, Any]:
        session = self._sessions.get(session_id)
        if session is None:
            raise DriverError(f"Unknown Windows session '{session_id}'.")
        return session

    def _require_pywinauto_app(self) -> Any:
        try:
            from pywinauto.application import Application
        except ImportError as exc:
            raise DriverError(
                "pywinauto is not installed. Run 'uv sync --all-packages --all-extras'."
            ) from exc

        return Application(backend="uia")

    def _resolve_element(
        self, session: dict[str, Any], locator: dict[str, Any], target: dict[str, Any]
    ) -> Any:
        try:
            from pywinauto import Desktop
        except ImportError as exc:
            raise DriverError(
                "pywinauto is not installed. Run 'uv sync --all-packages --all-extras'."
            ) from exc

        title = str(target.get("windowTitle") or locator.get("windowTitle") or ".*")
        window = Desktop(backend="uia").window(title_re=title)
        strategy = locator.get("strategy")
        value = locator.get("value")

        if strategy == "uia":
            return window.child_window(auto_id=value)
        if strategy == "text":
            return window.child_window(title=value)
        raise DriverError(f"Unsupported Windows locator strategy '{strategy}'.")

    def _click_coordinate(self, locator: dict[str, Any]) -> None:
        try:
            from pywinauto.mouse import click
        except ImportError as exc:
            raise DriverError(
                "pywinauto is not installed. Run 'uv sync --all-packages --all-extras'."
            ) from exc

        value = str(locator.get("value", ""))
        x, y = value.split(",", 1)
        click(coords=(int(x), int(y)))

    def _verify(
        self, session: dict[str, Any], assertion: dict[str, Any], target: dict[str, Any], root: Path
    ) -> dict[str, Any]:
        kind = assertion.get("kind")

        if kind in {"file_exists", "file_not_empty", "json_parseable", "csv_parseable"}:
            return verify_file_assertion(assertion, root=root)

        if kind == "window_exists":
            try:
                from pywinauto import Desktop

                title = str(assertion.get("title") or target.get("windowTitle") or ".*")
                exists = Desktop(backend="uia").window(title_re=title).exists(timeout=2)
                return {"kind": kind, "passed": exists, "title": title}
            except Exception as exc:
                return {"kind": kind, "passed": False, "error": str(exc)}

        return {"kind": kind, "passed": False, "error": "Unsupported Windows assertion."}

    def _screenshot(self, path: Path) -> str:
        from PIL import ImageGrab

        ImageGrab.grab().save(path)
        return str(path)
