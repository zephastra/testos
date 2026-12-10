import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from testos_contracts import (
    BrowserScenario,
    CheckObservation,
    DriverArtifact,
    DriverManifest,
    DriverResult,
    EngineProbe,
    ExecutionRequest,
    ExecutionResources,
)
from testos_driver_sdk import DriverContext, DriverRegistration
from testos_driver_sdk.probes import probe_executable

from .base import DriverContext as StepContext
from .web import WebPlaywrightDriver

MANIFEST = DriverManifest(
    id="playwright",
    name="Playwright 浏览器功能测试",
    version="0.3.0",
    engine="Chromium / Playwright",
    kinds=["browser"],
    platforms=["windows", "linux", "darwin"],
    capabilities={
        "cancellable": True,
        "distributed": False,
        "screenshots": True,
        "metrics": False,
        "requires_target_authorization": True,
    },
    scenario_schema=BrowserScenario.model_json_schema(),
)


class BrowserAdapter:
    manifest = MANIFEST

    def configure(self, configuration: dict[str, str]) -> None:
        if set(configuration) - {"executable_path"}:
            raise ValueError("unsupported engine configuration")
        self.executable = configuration.get("executable_path")

    def probe(self) -> EngineProbe:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                executable = Path(
                    getattr(self, "executable", None)
                    or os.getenv("TESTOS_BROWSER_EXECUTABLE")
                    or p.chromium.executable_path
                )
                if not executable.is_file() and not getattr(self, "executable", None):
                    root = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH") or executable.parents[2])
                    import playwright

                    package = Path(playwright.__file__).parent / "driver/package/browsers.json"
                    metadata = json.loads(package.read_text(encoding="utf-8"))
                    revision = next(
                        b["revision"]
                        for b in metadata["browsers"]
                        if b["name"] == "chromium-headless-shell"
                    )
                    shell_root = root / f"chromium_headless_shell-{revision}"
                    candidates = [
                        path
                        for name in ("chrome-headless-shell.exe", "chrome-headless-shell")
                        for path in shell_root.rglob(name)
                    ]
                    if candidates:
                        executable = candidates[0]
                return probe_executable(str(executable), ["--version"])
        except (ImportError, OSError, ValueError, StopIteration) as exc:
            return EngineProbe(
                available=False,
                reason=(
                    f"browser engine unavailable: {type(exc).__name__}; "
                    "install Playwright and Chromium on this node"
                ),
            )

    def self_test(self) -> EngineProbe:
        probe = self.probe()
        if not probe.available:
            return probe

        async def check() -> None:
            from playwright.async_api import async_playwright

            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True, executable_path=probe.executable)
                try:
                    page = await browser.new_page()
                    await page.set_content("<h1>TestOS engine self-check</h1>")
                    if await page.locator("h1").inner_text() != "TestOS engine self-check":
                        raise ValueError("browser assertion self-check failed")
                finally:
                    await browser.close()

        try:
            asyncio.run(asyncio.wait_for(check(), timeout=20))
            return probe.model_copy(
                update={
                    "reason": "browser launched and checked a local document; no target traffic"
                }
            )
        except Exception as exc:
            return probe.model_copy(
                update={
                    "available": False,
                    "reason": f"browser self-check failed: {type(exc).__name__}",
                }
            )

    def validate(self, request: ExecutionRequest) -> ExecutionResources:
        if request.kind != "browser":
            raise ValueError("Playwright driver supports browser scenarios only")
        scenario = BrowserScenario.model_validate(request.spec)
        if scenario.driver_options:
            raise ValueError("this driver version does not accept custom driver_options")
        return ExecutionResources(duration_seconds=scenario.timeout_seconds, concurrency=1, rate=1)

    def prepare(self, context: DriverContext) -> None:
        context.workdir.mkdir(parents=True, exist_ok=True)

    def execute(self, context: DriverContext, request: ExecutionRequest) -> DriverResult:
        probe = self.probe()
        if not probe.available:
            return DriverResult(error=probe.reason)
        return asyncio.run(
            self._execute(context, BrowserScenario.model_validate(request.spec), probe)
        )

    async def _execute(
        self, context: DriverContext, scenario: BrowserScenario, probe: EngineProbe
    ) -> DriverResult:
        driver = WebPlaywrightDriver()
        result = DriverResult()
        session_id = None
        denied: list[str] = []

        def authorize(url: str) -> None:
            if context.authorize_url is None:
                raise PermissionError("browser execution requires an application URL authorizer")
            try:
                context.authorize_url(url)
            except Exception:
                denied.append("out-of-scope browser request blocked")
                raise

        async def cancel_when_requested(task: asyncio.Task[Any]) -> None:
            while not task.done():
                if context.cancel_event.is_set():
                    task.cancel()
                    return
                await asyncio.sleep(0.1)

        active = asyncio.current_task()
        assert active is not None
        monitor = asyncio.create_task(cancel_when_requested(active))
        try:
            deadline = min(
                scenario.timeout_seconds,
                max(0.01, (context.deadline - datetime.now(UTC)).total_seconds()),
            )
            async with asyncio.timeout(deadline):
                session_id = await driver.start_session(
                    {"headless": True, "acceptDownloads": False, "executablePath": probe.executable}
                )
                request_count = 0

                def authorize_request(url: str, method: str) -> None:
                    nonlocal request_count
                    request_count += 1
                    if scenario.data_policy and request_count > scenario.data_policy.max_requests:
                        denied.append("浏览器请求数量超过已确认的数据策略预算")
                        raise PermissionError(denied[-1])
                    if (
                        scenario.data_policy
                        and scenario.data_policy.mode == "page_checks"
                        and method not in {"GET", "HEAD", "OPTIONS"}
                    ):
                        denied.append("页面检查模式阻止了写入请求")
                        raise PermissionError(denied[-1])
                    authorize(url)

                await driver.install_network_guard(session_id, authorize, authorize_request)
                steps = [{"type": "open", "url": str(scenario.target_url)}, *scenario.steps]
                records = []
                for index, action in enumerate(steps):
                    kind = action["type"]
                    if kind == "open":
                        authorize(
                            str(action.get("url") or action.get("target") or scenario.target_url)
                        )
                    folder = context.workdir / f"step-{index:04d}"
                    folder.mkdir()
                    step_context = StepContext(
                        context.run_id,
                        index,
                        context.workdir,
                        folder,
                        {},
                        {"type": "web", "url": str(scenario.target_url)},
                    )
                    for phase in ("before",):
                        snapshot = await driver.get_snapshot(session_id)
                        path = context.workdir / f"{index:04d}-{phase}.json"
                        path.write_text(json.dumps(snapshot), encoding="utf-8")
                        result.artifacts.append(
                            DriverArtifact(path=str(path), kind="snapshot", text=True)
                        )
                    observed = await driver.execute_step(session_id, action, step_context)
                    snapshot = await driver.get_snapshot(session_id)
                    authorize(snapshot["url"])
                    path = context.workdir / f"{index:04d}-after.json"
                    path.write_text(json.dumps(snapshot), encoding="utf-8")
                    result.artifacts.append(
                        DriverArtifact(path=str(path), kind="snapshot", text=True)
                    )
                    try:
                        await driver.capture_preview(
                            session_id, context.workdir / "live-preview.png"
                        )
                    except Exception:
                        pass
                    if not observed.passed:
                        try:
                            failure_path = context.workdir / f"failure-{index:04d}.png"
                            failure = await driver.capture_failure(
                                session_id,
                                failure_path,
                                action.get("locator") or action.get("assertion", {}).get("locator"),
                            )
                            observed.verifier_result.update(failure)
                            result.artifacts.append(
                                DriverArtifact(path=str(failure_path), kind="screenshot")
                            )
                        except Exception:
                            pass
                    records.append(
                        {
                            "index": index,
                            "action": kind,
                            "passed": observed.passed,
                            "message": observed.message,
                            "details": observed.verifier_result,
                        }
                    )
                    if kind == "assert":
                        result.checks.append(
                            CheckObservation(
                                index=index,
                                name=str(action["assertion"]["kind"]),
                                passed=observed.passed,
                                details=observed.verifier_result,
                            )
                        )
                    for artifact in observed.artifacts:
                        result.artifacts.append(
                            DriverArtifact(path=str(artifact["path"]), kind="screenshot")
                        )
                    if not observed.passed:
                        if kind != "assert" or "error" in observed.verifier_result:
                            result.error = observed.message or "browser action failed"
                        break
                result.details["steps"] = records
        except (Exception, asyncio.CancelledError) as exc:
            result.error = str(exc) or type(exc).__name__
        finally:
            monitor.cancel()
            preview = context.workdir / "live-preview.png"
            if preview.is_file():
                result.artifacts.append(DriverArtifact(path=str(preview), kind="screenshot"))
            if session_id:
                try:
                    await asyncio.wait_for(driver.stop_session(session_id), timeout=10)
                except Exception as exc:
                    result.error = f"browser cleanup failed: {type(exc).__name__}"
        if denied:
            result.error = denied[0]
        return result

    def cleanup(self, context: DriverContext) -> None:
        pass


def register() -> DriverRegistration:
    return DriverRegistration(MANIFEST, BrowserAdapter)
