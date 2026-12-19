"""Opt-in live UI test. Requires local API, Worker, k6, target and an owner."""

import asyncio
import os
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_CONSOLE_E2E") != "1",
    reason="set TESTOS_RUN_CONSOLE_E2E=1 with a running local stack and owner credentials",
)


def test_real_console_roundtrip() -> None:
    playwright = pytest.importorskip("playwright.async_api")

    async def exercise() -> None:
        async with playwright.async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            base = os.getenv("TESTOS_WEB_URL", "http://127.0.0.1:3001")
            scenario_id = f"e2e-{uuid4().hex[:12]}"
            try:
                await page.goto(base + "/console")
                await page.wait_for_url("**/login")
                await page.get_by_label("邮箱", exact=True).fill(os.environ["TESTOS_E2E_EMAIL"])
                await page.get_by_label("密码", exact=True).fill(os.environ["TESTOS_E2E_PASSWORD"])
                await page.get_by_role("button", name="进入控制台").click()
                await page.wait_for_url(base + "/console")
                await page.get_by_role("button", name="全部应用", exact=True).click()
                await page.get_by_role("link", name="固定测试").click()
                await page.get_by_role("button", name="新建场景").click()
                await page.locator("input[name=id]").fill(scenario_id)
                await page.get_by_role("button", name="保存场景").click()
                row = page.get_by_role("row").filter(has_text=scenario_id)
                await row.wait_for()
                await row.get_by_role("button", name="运行测试").click()
                await page.locator(".os-decision[open] .decision-accept").click()
                await page.wait_for_url("**/runs/*")
                await page.get_by_text("COMPLETED", exact=True).wait_for(timeout=60000)
                await page.get_by_text("VALID", exact=True).wait_for()
                async with page.expect_download() as download_info:
                    await page.get_by_role("button", name="导出报告 JSON").click()
                download = await download_info.value
                assert download.suggested_filename.endswith("-report.json")
                await page.reload()
                await page.get_by_text("COMPLETED", exact=True).wait_for()
                await page.goto(base + "/runs/does-not-exist")
                await page.get_by_text("run not found", exact=False).wait_for()
                assert await page.get_by_role("heading", name="实际测量指标").count() == 0
                await page.goto(base + "/console")
                await page.get_by_role("button", name="个人菜单").click()
                await page.get_by_role("button", name="退出登录").click()
                await page.wait_for_url("**/login")
                assert await page.evaluate("localStorage.getItem('testos.session')") is None
            finally:
                await browser.close()

    asyncio.run(exercise())
