"""Opt-in acceptance of requirement -> case -> data -> k6 -> version review."""

import asyncio
import json
import os
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("TESTOS_RUN_CONSOLE_E2E") != "1",
    reason="requires real local console and owner",
)


def test_traceability_console_roundtrip():
    playwright = pytest.importorskip("playwright.async_api")

    async def exercise():
        suffix = uuid4().hex[:10]
        req_id, data_id, case_id, scenario_id = [
            f"{prefix}-{suffix}" for prefix in ("req", "data", "case", "scenario")
        ]
        base = os.getenv("TESTOS_WEB_URL", "http://127.0.0.1:3001")
        async with playwright.async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            try:
                await page.goto(base + "/console")
                await page.wait_for_url("**/login")
                await page.get_by_label("邮箱", exact=True).fill(os.environ["TESTOS_E2E_EMAIL"])
                await page.get_by_label("密码", exact=True).fill(os.environ["TESTOS_E2E_PASSWORD"])
                await page.get_by_role("button", name="进入控制台").click()
                await page.wait_for_url(base + "/console")
                # The team console starts empty. Create a workspace, then use it
                # from the shared project selector without refreshing the page.
                await page.locator(".os-rail").get_by_text("项目", exact=True).click()
                await page.get_by_text("工作空间管理", exact=True).first.click()
                drawer = page.locator(".pc-drawer")
                await drawer.get_by_text("新建工作空间", exact=True).click()
                await page.locator("input[name=id]").fill("space-" + suffix)
                await page.locator("input[name=name]").fill("Space " + suffix)
                await page.get_by_text("确认创建", exact=True).click()
                await drawer.get_by_text("Space " + suffix, exact=True).first.wait_for()
                await page.keyboard.press("Escape")
                await drawer.wait_for(state="detached")
                await page.locator(".px-switch").click()
                await page.locator(".px-menu").get_by_text("新建项目", exact=True).click()
                await page.locator(".px-dialog select").select_option("space-" + suffix)
                await page.locator(".px-dialog input").fill("Trace " + suffix)
                await page.get_by_text("创建项目", exact=True).click()
                await page.locator(".px-switch").get_by_text("Trace " + suffix).wait_for()
                await drawer.locator(".px-form").wait_for()
                await page.keyboard.press("Escape")
                await drawer.wait_for(state="detached")
                assets = page.locator(".os-rail").get_by_text("测试资产", exact=True)
                await assets.click()
                library = page.locator(".pc-library nav")
                await library.get_by_text("测试需求", exact=True).click()
                await page.get_by_role("button", name="新建需求", exact=True).click()
                await page.locator("input[name=id]").fill(req_id)
                await page.locator("input[name=title]").fill("验收：本机接口延迟")
                await page.locator("textarea[name=description]").fill(
                    "本机接口在稳态测量窗口内 p95 小于 500ms"
                )
                await page.locator("input[name=source_ref]").fill("acceptance-test#latency")
                await page.locator("input[name=source_version]").fill("v1")
                await page.locator("textarea[name=criteria]").fill("latency | p95 小于 500ms")
                await page.locator("input[name=confirmed]").check()
                await page.get_by_role("button", name="保存", exact=True).click()
                await page.get_by_role("row").filter(has_text=req_id).wait_for()
                await library.get_by_text("测试数据", exact=True).click()
                await page.get_by_role("button", name="新建测试数据", exact=True).click()
                await page.locator("input[name=id]").fill(data_id)
                await page.locator("input[name=title]").fill("验收：固定查询输入")
                await page.locator("textarea[name=parameters]").fill(
                    '{"variant":"trace-acceptance"}'
                )
                await page.locator("textarea[name=preparation]").fill("确认本机参考目标已启动")
                await page.locator("textarea[name=cleanup]").fill(
                    "检查测试产生的数据，无数据时无需操作"
                )
                await page.get_by_role("button", name="保存", exact=True).click()
                await page.get_by_role("row").filter(has_text=data_id).wait_for()
                await library.get_by_text("测试用例", exact=True).click()
                await page.get_by_role("button", name="新建用例", exact=True).click()
                await page.locator("input[name=id]").fill(case_id)
                await page.locator("input[name=title]").fill("验收：接口 p95 检查")
                await page.locator("textarea[name=steps]").fill("对参考接口施加场景声明的负载")
                await page.locator("textarea[name=expected_result]").fill("稳态 p95 小于 500ms")
                await page.locator("select[name=dataset]").select_option(data_id + "@1")
                await page.locator("fieldset select").nth(0).select_option(req_id + "@1")
                await page.get_by_role("button", name="保存", exact=True).click()
                await page.get_by_role("row").filter(has_text=case_id).wait_for()
                await page.get_by_role("link", name="配置场景并执行", exact=True).click()
                await page.get_by_role("button", name="新建场景", exact=True).click()
                await page.locator("input[name=id]").fill(scenario_id)
                await page.locator("select[name=test_cases]").select_option(case_id + "@1")
                await page.get_by_role("button", name="保存场景", exact=True).click()
                row = page.get_by_role("row").filter(has_text=scenario_id)
                await row.wait_for()
                await row.get_by_role("button", name="运行测试").click()
                await page.locator(".os-decision[open] .decision-accept").click()
                await page.wait_for_url("**/runs/*")
                run_url = page.url
                await page.get_by_text("COMPLETED", exact=True).wait_for(timeout=60000)
                await page.get_by_role("heading", name="需求、用例与数据追溯").wait_for()
                session = json.loads(await page.evaluate("localStorage.getItem('testos.session')"))
                response = await page.request.get(
                    "http://127.0.0.1:8000/runs/" + run_url.rsplit("/", 1)[1] + "/report",
                    headers={"Authorization": "Bearer " + session["access_token"]},
                )
                report = await response.json()
                assert report["run"]["validity"] == "VALID", report["run"]["reasons"]
                assert report["traceability"]["snapshot"]["dataset"]["id"] == data_id
                assert report["traceability"]["snapshot"]["preparation_confirmed_by"]
                assert report["traceability"]["results"][0]["outcome"] == "PASS"
                await assets.click()
                await library.get_by_text("测试需求", exact=True).click()
                row = page.get_by_role("row").filter(has_text=req_id)
                await row.get_by_text("关联检查通过", exact=True).wait_for()
                await row.get_by_role("button", name="修订").click()
                await page.locator("input[name=source_version]").fill("v2")
                await page.get_by_role("button", name="保存新版本", exact=True).click()
                await row.get_by_text("待复核", exact=True).wait_for()
                await page.goto(run_url)
                await page.get_by_role("heading", name="需求、用例与数据追溯").wait_for()
                assert req_id + "@1" in await page.locator("main").inner_text()
                assert not errors, errors
            finally:
                await browser.close()

    asyncio.run(exercise())
