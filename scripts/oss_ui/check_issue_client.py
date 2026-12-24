"""One synthetic two-field trial. Only explicit --approved-codex modes bill a client."""

import asyncio
import json
import os
import re
import runpy
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from testos_cli import ui_agent
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import DEFAULT_AXE, Tour

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_batch_client import serve  # noqa: E402
from check_flaskr_blind import verify_client  # noqa: E402
from check_path_client import ORDER, TOOLS  # noqa: E402

PROMPT = """Use only TestOS on a fictional form. Call observe_ui once.
You have one trial. Prioritize the field with an accessibility finding.
Check whether it keeps typed text. Call try_control once with decision={turn, action}
using the current turn and your chosen id. Omit purpose. Then call observe_ui once
to recheck the saved evidence. Summarize trial, recovery, and remaining concerns.
No other tools. Do not submit."""


async def scripted(args):
    """Exercise the same protocol without attributing the choice to a model."""
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        assert {tool.name for tool in (await client.list_tools()).tools} == set(TOOLS)

        async def call(name, **kw):
            result = await client.call_tool(name, kw)
            assert not result.isError
            return json.loads(result.content[0].text)

        offer = await call(TOOLS[0])
        (target,) = [c for c in offer["available"] if c.get("finding")]
        result = await call(TOOLS[1], decision=dict(turn=offer["turn"], action=target["id"]))
        assert result == await call(TOOLS[0]) and result["status"] == "FINISHED"


def recheck(root):
    cfg = read(root / "setup.json")
    assert re.fullmatch(r"tour-[a-f0-9]{32}", cfg["source"])
    assert re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", cfg["approval"])
    folder = root / "artifacts" / cfg["source"]
    run = "explore-" + cfg["approval"].partition(".")[0]
    archive = folder.parent / run
    record = read(archive / "report.json")
    digest = fingerprint(record)
    assert record["approval"] == cfg["approval"]
    summary = ui_agent.result_summary(folder, cfg["sha"], run, digest)
    draft = read(archive / "approval.json")["plan"]
    first = ui_agent.observation(draft, cfg["approval"], [])
    final = ui_agent.observation(draft, cfg["approval"], record["history"], record["reason"])
    final.update(run=run, report_sha=digest, evidence=summary["checks"])
    assert len(first["available"]) == 2 and draft["limit"] == 1
    (target,) = [c for c in first["available"] if c.get("finding") == "label"]
    (item,) = summary["checks"]
    assert item["id"] == target["id"] and item["operated"] and item["recovered"]
    assert item["observations"]["label_finding"] == "REVIEW"
    assert item["result"] == ("FAIL" if cfg["broken"] else "PASS")
    assert item["observations"]["retained_trial_value"] is (not cfg["broken"])
    assert summary["submission"] == "NOT_RUN" and summary["business_result"] == "INCONCLUSIVE"
    proof = dict(source=cfg["sha"], run=run, digest=digest, summary=summary)
    if cfg["live"]:
        decision = dict(turn=first["turn"], action=item["id"])
        calls = [
            (ORDER[0], fingerprint({}), fingerprint(first)),
            (ORDER[1], fingerprint(dict(decision=decision)), fingerprint(final)),
            (ORDER[2], fingerprint({}), fingerprint(final)),
        ]
        proof["client"] = verify_client(root, PROMPT, calls)
    if (root / "proof.json").exists():
        assert proof == read(root / "proof.json")
    return proof


def run(root, mode, placement):
    import check_form_agent as sample

    live = mode != "--offline"
    root.mkdir()
    broken = placement != "control"
    field = b"""<input oninput="if(this.value)this.value='0'">""" if broken else b"<input>"
    other = b"<label>Example<input></label>"
    sample.HTML = (
        b"<form>" + (field + other if placement == "first" else other + field) + b"</form>"
    )
    args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root)]
    with sample.fixture() as port:
        plan, _ = pin_map(
            Tour(
                origin=f"http://127.0.0.1:{port}",
                pages=["/"],
                discover=True,
                explore="state-v1",
                axe=True,
            )
        )
        folder, _, sha = execute(plan, root / "artifacts", "")
        grant = ui_agent.preview(folder, sha, "forms", 1)
        cards = list(grant["sharing"].values())
        assert len(cards) == 2 and all(c["type"] == "text" for c in cards)
        assert [c.get("finding") for c in cards] == (
            ["label", None] if placement == "first" else [None, "label"]
        )
        assert "Example" not in str(cards) and grant["context"] == "anonymous"
        write(
            root / "setup.json",
            dict(
                read_only=False,
                after="",
                browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
                source=folder.name,
                sha=sha,
                live=live,
                broken=broken,
                approval=grant["approval"],
            ),
        )
        if live:
            harness = runpy.run_path(str(HERE.parent / "check-local-agent.py"))
            harness["run_client"](
                root,
                args,
                PROMPT,
                TOOLS,
                ui_receipts=True,
                static_tools=mode == "--approved-codex-static",
            )
        else:
            asyncio.run(scripted(args))
    proof = recheck(root)
    write(root / "proof.json", proof)
    print(json.dumps(proof))


if __name__ == "__main__" and __debug__:
    mode, root = sys.argv[1], Path(sys.argv[2]).resolve()
    if mode == "--serve":
        os.environ["TESTOS_AXE_PATH"] = str(HERE.parents[1] / DEFAULT_AXE)
        serve(root)
    elif mode in ("--recheck", "--strict"):
        if not (root / "proof.json").is_file():
            raise SystemExit("No saved trial receipt")
        proof = recheck(root)
        print(json.dumps(proof))
        if mode == "--strict" and proof.get("client", {}).get("strict") != "EXPECTED_EVENTS":
            raise SystemExit(2)
    elif mode in ("--offline", "--approved-codex", "--approved-codex-static") and sys.argv[3] in (
        "first",
        "last",
        "control",
    ):
        run(root, mode, sys.argv[3])
    else:
        raise SystemExit("Use --offline NEW_DIRECTORY first|last|control or --recheck DIRECTORY")
