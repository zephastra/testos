"""No application enumeration, desktop capture, keyboard input or external site."""

import ctypes
import os
import sys
from ctypes import wintypes as w
from typing import Any

import pytest
from testos_contracts.ui_state import ToggleObservation
from testos_gui.base import DriverError
from testos_gui.windows import WindowsUIADriver


@pytest.mark.parametrize("start", [True, False])
def test_toggle_evidence(start: bool) -> None:
    assert ToggleObservation(before=start, observed=None, after=start).outcome() == "UNTESTED"
    assert ToggleObservation(before=start, observed=not start, after=None).outcome() == "UNTESTED"
    assert ToggleObservation(before=start, observed=not start, after=not start).outcome() == "FAIL"
    with pytest.raises(ValueError):
        ToggleObservation.model_validate(dict(before=start, observed=1, after=start))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows required")
@pytest.mark.parametrize(
    ("style", "expected"), [(3, "PASS"), (2, "FAIL"), (3 | 0x08000000, "DENIED"), (0, "DENIED")]
)
def test_owned_window(style: int, expected: str) -> None:
    ui = ctypes.WinDLL("user32")
    create = ui.CreateWindowExW
    create.restype = w.HWND
    create.argtypes = [
        w.DWORD,
        w.LPCWSTR,
        w.LPCWSTR,
        w.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        w.HWND,
        w.HMENU,
        w.HINSTANCE,
        w.LPVOID,
    ]
    ui.DestroyWindow.argtypes = [w.HWND]
    parent = create(0, "STATIC", "", 0, 0, 0, 200, 100, None, None, None, None)
    assert parent
    try:
        child = create(0, "BUTTON", "", 0x40000000 | style, 0, 0, 80, 30, parent, 27, None, None)
        assert child
        driver = WindowsUIADriver()
        with pytest.raises(DriverError):
            driver.check_owned_checkbox(parent, 28)
        if expected == "DENIED":
            with pytest.raises(DriverError):
                driver.check_owned_checkbox(parent, 27)
        else:
            result = driver.check_owned_checkbox(parent, 27)
            assert result.outcome() == expected and result.before is False and result.after is False
    finally:
        ui.DestroyWindow(parent)


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("TESTOS_RUN_GUI_INTEGRATION") != "1", reason="requires Chromium")
@pytest.mark.parametrize(("sticky", "expected"), [(False, "PASS"), (True, "FAIL")])
async def test_browser(sticky: bool, expected: str) -> None:
    from playwright.async_api import async_playwright
    from testos_gui.exercises import discover, exercise

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        try:
            page = await browser.new_page()
            html = '<input type="checkbox" ' + ('onclick="return false"' if sticky else "") + ">"
            await page.route(
                "**/*", lambda route: route.fulfill(content_type="text/html", body=html)
            )
            await page.goto("https://testos.invalid/")
            (op,) = await discover(page, "/")
            check: dict[str, Any] = {}
            await exercise(page, op, check, lambda: False)
            assert check["result"] == expected and check["actual"]["restored"] is True
        finally:
            await browser.close()
