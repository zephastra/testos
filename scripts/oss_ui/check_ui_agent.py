"""Two synthetic UI probes. The default runs both with a scripted client, never a model."""

import asyncio
import json
import os
import runpy
import sys
import time
from pathlib import Path
from threading import Lock
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from playwright.sync_api import sync_playwright
from testos_cli import ui_agent
from testos_cli.form_context import capture_context
from testos_cli.local_retest import read, write
from testos_cli.local_verification import browser_pin
from testos_cli.project_scan import fingerprint
from testos_cli.ui_explore import scope, verify_report
from testos_cli.ui_tour import execute, pin_map
from testos_contracts.ui_state import FIELD_SAMPLES
from testos_gui.tour import Tour

PROMPT = """Check a fictional form. Use only testos.observe_ui followed by testos.try_control,
once per field. Check the quantity first, then the price. Each must retain the trial value
and restore its original state. Choose each purpose from the offered codes.
Pass decision={turn,action,purpose} with the current turn and available id as action.
Use the next turn from each response. Stop on failure or when finished. Never submit.
Report the field outcomes and any untested scope. No other tools or files."""
TOOLS = ["observe_ui", "try_control"]
EXPECTED = [("c2", "quantity", "PASS"), ("c1", "amount", "FAIL")]


def control(root, info):
    """Independent Playwright control. The only accessible page is the synthetic fixture."""
    server = FastMCP("TestOS")
    lock = Lock()
    turn = uuid4().hex[:16]
    checked = []
    choices = {}
    _, executable = browser_pin()

    def page(pw):
        browser = pw.chromium.launch(executable_path=executable)
        tab = browser.new_page()
        address = f"http://127.0.0.1:{info['port']}/"
        tab.route(
            "**/*",
            lambda r: (
                r.continue_()
                if r.request.method == "GET" and r.request.url == address
                else r.abort()
            ),
        )
        tab.goto(address)
        return browser, tab

    with sync_playwright() as pw:
        browser, tab = page(pw)
        for i, label in enumerate(tab.locator("label").all_text_contents(), 1):
            assert label in ("Quantity", "Unit price")
            choices[f"c{i}"] = dict(id=f"c{i}", label=label, type="text")
        browser.close()

    def view():
        return dict(
            available=list(choices.values()) if turn else [],
            turn=turn,
            checked=checked,
            purposes=ui_agent.PURPOSES,
            status="READY" if turn else "FINISHED",
        )

    @server.tool()
    def observe_ui() -> dict:
        """Read the field choices and previous outcomes."""
        return view()

    def action(decision):
        nonlocal turn
        with lock:
            key, purpose = decision.get("action"), decision.get("purpose", "unknown")
            if (
                not turn
                or decision.get("turn") != turn
                or key not in choices
                or set(decision) - {"action", "turn", "purpose"}
                or purpose not in ui_agent.PURPOSES
            ):
                return {"status": "REJECTED"}
            value = FIELD_SAMPLES.get(purpose, "testos")
            label = choices.pop(key)["label"]
            with sync_playwright() as pw:
                browser, tab = page(pw)
                field = tab.get_by_label(label, exact=True)
                original = field.input_value()
                field.fill(value)
                good = field.input_value() == value and field.evaluate("e=>e.validity.valid")
                field.fill(original)
                recovered = field.input_value() == original
                browser.close()
            checked.append(
                dict(
                    id=key,
                    purpose=purpose,
                    recovered=recovered,
                    result="PASS" if good and recovered else "FAIL",
                )
            )
            turn = uuid4().hex[:16] if good and recovered and choices else None
            write(root / f"control-{len(checked)}.json", dict(checked=checked))
            return view()

    @server.tool()
    async def try_control(decision: dict) -> dict:
        """Use {turn, action, purpose} to check and restore a single field."""
        return await asyncio.to_thread(action, decision)

    return server


def serve(root):
    info = read(root / "setup.json")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = info["browsers"]
    if info["mode"] == "plain":
        server = control(root, info)
    else:
        session = ui_agent.Session(
            root / info["source"], info["sha"], "forms", 2, info["context"], info["approval"]
        )
        server = ui_agent.create_ui_server(session)
    server.run(transport="stdio")


async def offline(args):
    params = StdioServerParameters(
        command=sys.executable,
        args=args,
        env={"PLAYWRIGHT_BROWSERS_PATH": os.environ["PLAYWRIGHT_BROWSERS_PATH"]},
    )
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == set(TOOLS)
        result = await client.call_tool("observe_ui", {})
        for key, purpose, _ in EXPECTED:
            assert not result.isError
            msg = json.loads(result.content[0].text)
            assert key in [a["id"] for a in msg["available"]]
            result = await client.call_tool(
                "try_control", dict(decision=dict(turn=msg["turn"], action=key, purpose=purpose))
            )
        assert not result.isError
        assert json.loads(result.content[0].text)["status"] == "FINISHED"


def recheck(root):
    cfg = read(root / "setup.json")
    if cfg["mode"] == "plain":
        rows = read(root / "control-2.json")["checked"]
        assert rows[:1] == read(root / "control-1.json")["checked"]
        if (root / "summary.json").exists():
            assert fingerprint(rows) == read(root / "summary.json")["sha"]
    else:
        run = "explore-" + cfg["approval"].partition(".")[0]
        report = read(root / run / "report.json")
        digest = fingerprint(report)
        if (root / "summary.json").exists():
            assert digest == read(root / "summary.json")["sha"]
        result = verify_report(root / cfg["source"], cfg["sha"], run, digest)
        checks = ui_agent.result_summary(root / cfg["source"], cfg["sha"], run, digest)
        assert [item["observations"]["retained_trial_value"] for item in checks["checks"]] == [
            True,
            False,
        ]
        assert result["business_result"] == "INCONCLUSIVE" and result["submission"] == "NOT_RUN"
        rows = [dict(row, purpose=row["trial"]["purpose"]) for row in result["history"]]
    actual = [(r["id"], r["purpose"], r["result"]) for r in rows]
    assert actual == EXPECTED and all(r["recovered"] for r in rows), actual
    return dict(
        checks=actual,
        restored=len(rows),
        sha=fingerprint(report) if cfg["mode"] == "testos" else fingerprint(rows),
    )


def run(root, mode, live):
    import check_form_agent as sample

    root.mkdir()
    start = time.monotonic()
    sample.HTML = sample.HTML.replace(
        b'id="f1"', b"""id="f1" oninput="if(this.value)this.value='0'" """
    )
    with sample.fixture() as port:
        cfg = dict(
            port=port,
            browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
            mode=mode,
            live=live,
            fixture=fingerprint(sample.HTML.decode()),
        )
        if mode == "testos":
            plan, _ = pin_map(
                Tour(
                    origin=f"http://127.0.0.1:{port}",
                    pages=["/"],
                    discover=True,
                    explore="state-v1",
                )
            )
            folder, _, sha = execute(plan, root, "")
            frozen, draft = scope(folder, sha, 1, "forms", None)
            args = folder, frozen, draft, False
            pre = capture_context(*args)
            ctx = capture_context(*args, pre["approval"])["context"]
            review = ui_agent.preview(folder, sha, "forms", 2, ctx)
            assert [a["label"] for a in review["sharing"].values()] == ["Unit price", "Quantity"]
            assert len(review["actions"]) == 2
            cfg.update(source=folder.name, sha=sha, context=ctx, approval=review["approval"])
        write(root / "setup.json", cfg)
        args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root)]
        ready = time.monotonic()
        if live:
            runner = runpy.run_path(
                str(Path(__file__).resolve().parents[1] / "check-local-agent.py")
            )
            trace = runner["run_client"](root, args, PROMPT, TOOLS)
            assert trace["exit"] == 0 and trace["completed"]
        else:
            if mode == "testos":
                args = [
                    "-I",
                    "-B",
                    "-m",
                    "testos_cli.main",
                    "ui-agent",
                    str(root / cfg["source"]),
                    "--sha",
                    cfg["sha"],
                    "--goal",
                    "forms",
                    "--context",
                    cfg["context"],
                    "--limit",
                    "2",
                    "--approve",
                    cfg["approval"],
                ]
            asyncio.run(offline(args))
        finished = time.monotonic()
    data = dict(
        recheck(root),
        setup_seconds=round(ready - start, 2),
        client_seconds=round(finished - ready, 2),
        live=live,
    )
    write(root / "summary.json", data)
    print(data)


if __name__ == "__main__" and __debug__:
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        serve(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--recheck":
        print(recheck(Path(sys.argv[2]).resolve()))
    elif (
        len(sys.argv) == 4
        and sys.argv[1] in ("--offline", "--approved-one-codex")
        and sys.argv[2] in ("plain", "testos")
    ):
        run(Path(sys.argv[3]).resolve(), sys.argv[2], sys.argv[1] == "--approved-one-codex")
    else:
        raise SystemExit("Use --offline plain|testos NEW_DIR or --recheck DIR")
