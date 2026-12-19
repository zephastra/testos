from pathlib import Path
from typing import Any, cast

from .actions import action_type
from .base import DriverContext, DriverError, StepExecutionResult
from .verifiers import verify_file_assertion


class WebPlaywrightDriver:
    platform = "web"

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}
        self._counter = 0

    async def start_session(self, config: dict[str, Any]) -> str:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            raise DriverError(
                "Playwright is not installed. Run 'uv sync --all-packages --all-extras' "
                "and then 'python -m playwright install chromium'."
            ) from exc

        self._counter += 1
        session_id = f"web_{self._counter}"
        playwright = await async_playwright().start()
        try:
            browser = await playwright.chromium.launch(
                headless=bool(config.get("headless", True)),
                executable_path=config.get("executablePath"),
            )
            context = await browser.new_context(
                accept_downloads=bool(config.get("acceptDownloads", True)),
                service_workers="block",
                viewport=cast(Any, config.get("viewport") or {"width": 1440, "height": 900}),
            )
            page = await context.new_page()
        except BaseException:
            await playwright.stop()
            raise
        self._sessions[session_id] = {
            "playwright": playwright,
            "browser": browser,
            "context": context,
            "page": page,
        }
        return session_id

    async def stop_session(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session is None:
            return

        try:
            await session["context"].close()
        finally:
            try:
                await session["browser"].close()
            finally:
                await session["playwright"].stop()

    async def get_snapshot(self, session_id: str) -> dict[str, Any]:
        page = self._page(session_id)
        return {"url": page.url, "title": await page.title()}

    async def inspect_local_page(self, url: str, *, sample: bool = False) -> dict[str, Any]:
        """Use a separate context, never attach observers to a replay session."""
        from .inspection import SAMPLE, local_origin, observe

        local_origin(url)
        if sample and url != SAMPLE:
            raise ValueError("Invalid sample address")
        session = await self.start_session({"headless": True, "acceptDownloads": False})
        try:
            return await observe(self._page(session), url, sample=sample)
        finally:
            await self.stop_session(session)

    async def capture_preview(self, session_id: str, path: Path) -> None:
        content = await self._page(session_id).screenshot(type="png", full_page=False, timeout=2000)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.replace(path)

    async def capture_failure(
        self, session_id: str, path: Path, locator: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        page = self._page(session_id)
        region = None
        if locator:
            try:
                box = await self._locator(page, locator).first.bounding_box(timeout=1500)
                if box:
                    scroll = await page.evaluate("({x:window.scrollX,y:window.scrollY})")
                    region = {**box, "x": box["x"] + scroll["x"], "y": box["y"] + scroll["y"]}
            except Exception:
                pass
        await page.screenshot(path=path, full_page=True, timeout=3000)
        return {"screenshot_path": str(path), "region": region, "locator": locator}

    async def install_network_guard(
        self, session_id: str, authorize_url: Any, authorize_request: Any = None
    ) -> None:
        session = self._sessions[session_id]

        async def route_request(route: Any) -> None:
            try:
                if authorize_request:
                    authorize_request(route.request.url, route.request.method)
                else:
                    authorize_url(route.request.url)
            except Exception:
                await route.abort("blockedbyclient")
                return
            await route.continue_()

        await session["context"].route("**/*", route_request)

        async def close_socket(route: Any) -> None:
            try:
                authorize_url(route.url)
            except Exception:
                pass
            finally:
                await route.close()

        await session["context"].route_web_socket("**/*", close_socket)

    async def execute_step(
        self,
        session_id: str,
        action: dict[str, Any],
        context: DriverContext,
    ) -> StepExecutionResult:
        page = self._page(session_id)
        kind = action_type(action)

        try:
            if kind == "open":
                target = str(
                    action.get("target") or action.get("url") or context.target.get("url") or ""
                )
                if not target:
                    raise DriverError("open action requires target or url.")
                await page.goto(target, wait_until="domcontentloaded")
                return StepExecutionResult(
                    True, f"Opened {target}", {"kind": "open", "passed": True}
                )

            if kind == "click":
                await self._locator(page, action["locator"]).click()
                return StepExecutionResult(
                    True, "Clicked locator.", {"kind": "click", "passed": True}
                )

            if kind == "type":
                await self._locator(page, action["locator"]).fill(str(action.get("text", "")))
                return StepExecutionResult(True, "Typed text.", {"kind": "type", "passed": True})

            if kind == "press":
                await page.keyboard.press(str(action["keys"]))
                return StepExecutionResult(True, "Pressed keys.", {"kind": "press", "passed": True})

            if kind == "select":
                await self._locator(page, action["locator"]).select_option(
                    str(action.get("value", ""))
                )
                return StepExecutionResult(
                    True, "Selected value.", {"kind": "select", "passed": True}
                )

            if kind == "wait_for":
                await self._wait_for(page, action)
                return StepExecutionResult(
                    True, "Wait condition satisfied.", {"kind": "wait_for", "passed": True}
                )

            if kind == "assert":
                result = await self._verify(page, action.get("assertion") or {}, context.run_dir)
                return StepExecutionResult(
                    bool(result.get("passed")), result.get("message", ""), result
                )

            if kind == "screenshot":
                path = context.step_dir / f"{action.get('name') or 'screenshot'}.png"
                await page.screenshot(path=path, full_page=bool(action.get("fullPage", True)))
                return StepExecutionResult(
                    True,
                    "Screenshot captured.",
                    {"kind": "screenshot", "passed": True},
                    artifacts=[
                        {
                            "type": "screenshot",
                            "path": str(path),
                            "metadata": {"stepIndex": context.step_index},
                        }
                    ],
                    screenshot_path=str(path),
                )

            raise DriverError(f"Unsupported web action '{kind}'.")
        except Exception as exc:
            return StepExecutionResult(
                False, str(exc), {"kind": kind, "passed": False, "error": str(exc)}
            )

    async def collect_artifacts(self, session_id: str) -> list[dict[str, Any]]:
        self._page(session_id)
        return []

    def _page(self, session_id: str) -> Any:
        session = self._sessions.get(session_id)
        if session is None:
            raise DriverError(f"Unknown web session '{session_id}'.")
        return session["page"]

    def _locator(self, page: Any, locator: dict[str, Any]) -> Any:
        strategy = locator.get("strategy")
        value = locator.get("value")

        if strategy == "role":
            role = locator.get("role") or value
            name = locator.get("name")
            return page.get_by_role(role, name=name) if name else page.get_by_role(role)
        if strategy == "text":
            return page.get_by_text(value)
        if strategy == "css":
            return page.locator(value)
        if strategy == "xpath":
            return page.locator(f"xpath={value}")
        if strategy == "testid":
            return page.get_by_test_id(value)

        raise DriverError(f"Unsupported web locator strategy '{strategy}'.")

    async def _wait_for(self, page: Any, action: dict[str, Any]) -> None:
        timeout = int(action.get("timeoutMs", 5000))
        condition = action.get("condition") or {}
        kind = condition.get("kind")

        if kind == "visible":
            await self._locator(page, condition["locator"]).wait_for(
                state="visible", timeout=timeout
            )
            return
        if kind == "hidden":
            await self._locator(page, condition["locator"]).wait_for(
                state="hidden", timeout=timeout
            )
            return
        if kind == "url_contains":
            text = str(condition.get("text", ""))
            await page.wait_for_url(lambda url: text in str(url), timeout=timeout)
            return

        raise DriverError(f"Unsupported wait condition: {kind}")

    async def _verify(self, page: Any, assertion: dict[str, Any], root: Path) -> dict[str, Any]:
        kind = assertion.get("kind")

        if kind in {"file_exists", "file_not_empty", "json_parseable", "csv_parseable"}:
            return verify_file_assertion(assertion, root=root)

        if kind == "url_contains":
            text = str(assertion.get("text", ""))
            passed = text in page.url
            return {"kind": kind, "passed": passed, "expected": text, "actual": page.url}

        if kind == "visible":
            visible = await self._locator(page, assertion["locator"]).is_visible()
            return {"kind": kind, "passed": visible}

        if kind == "hidden":
            hidden = not await self._locator(page, assertion["locator"]).is_visible()
            return {"kind": kind, "passed": hidden}

        if kind == "text_contains":
            locator = self._locator(page, assertion["locator"])
            actual = await locator.inner_text()
            expected = str(assertion.get("text", ""))
            return {
                "kind": kind,
                "passed": expected in actual,
                "expected": expected,
                "actual": actual,
            }

        return {"kind": kind, "passed": False, "error": "Unsupported web assertion."}
