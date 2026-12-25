"""Probe separate approvals and repeatable result reads on a fictional local page."""

import asyncio
import hashlib
import json
import os
import re
import runpy
import sys
from pathlib import Path
from time import monotonic

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from testos_cli import ui_agent
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint
from testos_cli.ui_explore import coverage_report
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour

PROMPT = """Use only the two testos tools on a fictional UI. Check the single approved control.
Call observe_ui once. Call try_control exactly once with decision={turn, action} using the
current turn and the offered id as action. Then call observe_ui once to recheck the saved
evidence. Report the observed result, restoration and anything still untested.
Stop. Never submit."""
TOOLS = ["observe_ui", "try_control"]
ORDER = [*TOOLS, "observe_ui"]


def serve(stage):
    cfg = read(stage / "setup.json")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = cfg["browsers"]
    session = ui_agent.Session(
        stage.parent / cfg["source"],
        cfg["sha"],
        "paths",
        1,
        "anonymous",
        cfg["approval"],
        follow=cfg["follow"],
    )
    ui_agent.create_ui_server(session).run(transport="stdio")


async def offline(args):
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == set(TOOLS)

        async def call(tool, **kw):
            result = await client.call_tool(tool, kw)
            assert not result.isError
            return json.loads(result.content[0].text)

        view = await call(TOOLS[0])
        (card,) = view["available"]
        done = await call(TOOLS[1], decision=dict(turn=view["turn"], action=card["id"]))
        assert done["status"] == "FINISHED" and done == await call(TOOLS[0])


def check_live(stage, prompt, order, root, summary, digest):
    """Cross-check the client-visible replies against an independently verified local run."""
    started = read(stage / "started.json")
    trace = read(stage / "client.json")
    expected = [fingerprint(summary)]
    if order == ORDER:
        draft = read(root / "approval.json")["plan"]
        report = read(root / "report.json")
        assert fingerprint(report) == digest and len(report["history"]) == 1
        initial = ui_agent.observation(draft, report["approval"], [])
        final = ui_agent.observation(draft, report["approval"], report["history"], report["reason"])
        final.update(run=root.name, report_sha=digest, evidence=summary["checks"])
        expected = [fingerprint(initial), fingerprint(final), fingerprint(final)]
    actual = trace.get("reply_sha")
    prompt_matches = started["prompt_sha"] == hashlib.sha256(prompt.encode()).hexdigest()
    print(
        dict(
            local_evidence="rechecked",
            prompt_matches=prompt_matches,
            events_match=trace["events"] == order,
            expected_replies=len(expected),
            replies="missing"
            if actual is None
            else "matched"
            if actual == expected
            else "mismatch",
            client_errors=len(trace["errors"]),
            extra_tool_events=len(trace.get("attempts", [])) if "attempts" in trace else None,
        ),
        flush=True,
    )
    assert prompt_matches, "Changed client prompt"
    assert trace["completed"] is True and type(trace["exit"]) is int and trace["exit"] == 0
    assert trace["calls"] == [dict(tool=k, complete=True) for k in order]
    assert all(c["complete"] is True for c in trace["calls"])
    assert trace["events"] == order and not trace.get("other"), "Unverified client events"
    assert trace["extra"] == [] and trace["diagnostics"] == [] and trace["errors"] == []
    assert started["ui_receipts"] is True and trace["attempts"] == [] and actual == expected


def checked(stage):
    cfg = read(stage / "setup.json")
    assert re.fullmatch(r"tour-[a-f0-9]{32}", cfg["source"])
    assert re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", cfg["approval"])
    folder = stage.parent / cfg["source"]
    assert folder.resolve() == folder
    run = "explore-" + cfg["approval"].partition(".")[0]
    assert (folder.parent / run).resolve() == folder.parent / run
    report = read(folder.parent / run / "report.json")
    assert report["approval"] == cfg["approval"]
    plan = read(folder.parent / run / "approval.json")["plan"]
    assert plan["goal"] == "paths" and plan["follow"] == cfg["follow"]
    digest = fingerprint(report)
    result = ui_agent.result_summary(folder, cfg["sha"], run, digest)
    (check,) = result["checks"]
    assert check["operated"] and check["recovered"] and check["result"] == "PASS"
    assert result["submission"] == "NOT_RUN" and result["business_result"] == "INCONCLUSIVE"
    # surface.py classifies the bounded input as a length check. Require both
    # boundary trials and restoration, including validation of the prerequisite.
    trail = report["history"][0]["trail"]
    expected = ["checkbox", "length"] if cfg["follow"] else ["checkbox"]
    assert check["kind"] == expected[-1] and [r["kind"] for r in trail] == expected
    assert all(row["actual"]["restored"] is True for row in trail)
    assert trail[0]["actual"]["changed"] is True
    if cfg["follow"]:
        assert all(
            trail[1]["actual"][k] is True for k in ("case_short", "case_length", "required_empty")
        )
    assert sum(int(row["replayed"]) for row in result["changes"]) == int(bool(cfg["follow"]))
    if cfg["live"]:
        check_live(stage, PROMPT, ORDER, folder.parent / run, result, digest)
    return run + ":" + digest


def recheck(root):
    info = read(root / "index.json")
    stages = info["live"]
    if type(stages) is bool:
        stages = [stages, stages]
    assert len(stages) == 2 and all(type(v) is bool for v in stages)
    refs = []
    for i in range(2):
        stage = root / str(i)
        cfg = read(stage / "setup.json")
        assert cfg["follow"] == (refs[-1] if refs else "")
        assert cfg["sha"] == info["sha"] and cfg["live"] is stages[i]
        assert cfg["source"] == info["source"]
        refs.append(checked(stage))
    assert refs == info["refs"]
    summary = coverage_report(root / info["source"], info["sha"], refs)
    assert summary["verified"] == 2
    return dict(verified=2, recovered=2, live=info["live"], submission="NOT_RUN")


def run(root, live_stages):
    import check_form_agent as sample

    root.mkdir()
    sample.HTML = b"""<input type=checkbox onchange="field.disabled=!this.checked">
    <input id=field disabled required minlength=3 maxlength=10>"""
    runner = runpy.run_path(str(Path(__file__).resolve().parents[1] / "check-local-agent.py"))
    with sample.fixture() as port:
        plan, _ = pin_map(
            Tour(origin=f"http://127.0.0.1:{port}", pages=["/"], discover=True, explore="state-v1")
        )
        folder, _, sha = execute(plan, root, "")
        refs = []
        seconds = []
        for i in range(2):
            live = live_stages[i]
            stage = root / str(i)
            stage.mkdir()
            follow = refs[-1] if refs else ""
            review = ui_agent.preview(folder, sha, "paths", 1, follow=follow)
            assert len(review["actions"]) == 1
            write(
                stage / "setup.json",
                dict(
                    browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
                    source=folder.name,
                    sha=sha,
                    approval=review["approval"],
                    follow=follow,
                    live=live,
                ),
            )
            args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(stage)]
            start = monotonic()
            if live:
                runner["run_client"](stage, args, PROMPT, TOOLS, ui_receipts=True)
            else:
                asyncio.run(offline(args))
            seconds.append(round(monotonic() - start, 2))
            refs.append(checked(stage))
    write(
        root / "index.json",
        dict(source=folder.name, sha=sha, refs=refs, live=live_stages, seconds=seconds),
    )
    print(recheck(root))


if __name__ == "__main__" and __debug__:
    if len(sys.argv) != 3:
        raise SystemExit("Use --offline NEW_DIR or --recheck DIR")
    mode, path = sys.argv[1], Path(sys.argv[2]).resolve()
    if mode == "--serve":
        serve(path)
    elif mode == "--recheck":
        print(recheck(path))
    elif mode == "--recheck-live-stage":
        assert read(path / "setup.json")["live"] is True
        print(checked(path))
    elif mode in ("--offline", "--approved-two-codex", "--approved-codex-handoff"):
        run(path, [mode == "--approved-two-codex", mode != "--offline"])
    else:
        raise SystemExit("Unknown mode")
