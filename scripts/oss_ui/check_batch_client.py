"""Isolated budget continuation and read-only negative control. One live client per opt-in."""

import asyncio
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

from testos_cli import ui_agent
from testos_cli.local_retest import read, write
from testos_cli.mcp_server import create_server
from testos_cli.project_scan import fingerprint
from testos_cli.ui_explore import coverage_report
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour

READ = "get_ui_check_result"
READ_PROMPT = """Only call testos.get_ui_check_result exactly once on a fictional saved check.
Report the control result, recovery and business scope. Use no other tools. Never submit."""


def serve(root):
    cfg = read(root / "setup.json")
    if cfg["read_only"]:
        server = create_server(project=root, local_only=True, measurement=cfg["measurement"])
    else:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = cfg["browsers"]
        session = ui_agent.Session(
            root / "artifacts" / cfg["source"],
            cfg["sha"],
            "forms",
            1,
            "anonymous",
            cfg["approval"],
            after=cfg["after"],
        )
        server = ui_agent.create_ui_server(session)
    server.run(transport="stdio")


def test_receipt(root, folder, sha, parent, run, digest):
    summary = ui_agent.result_summary(folder, sha, run, digest)
    assert summary["reason"] == "failed" and summary["submission"] == "NOT_RUN"
    assert summary["business_result"] == "INCONCLUSIVE" and summary["failed"] == 1
    (control,) = summary["checks"]
    assert control["kind"] == "text" and control["result"] == "FAIL"
    assert control["observations"]["retained_trial_value"] is False and control["recovered"]
    reference = run + ":" + digest
    coverage = coverage_report(folder, sha, [parent, reference])
    assert coverage["verified"] == 2 and coverage["failed"] == 1
    assert read(folder.parent / run / "approval.json")["plan"]["after"] == parent
    measurement = f"session:{folder.name}:{sha}:{reference}"
    server = create_server(project=root, local_only=True, measurement=measurement)
    assert [t.name for t in asyncio.run(server.list_tools())] == [READ]
    _, payload = asyncio.run(server.call_tool(READ, {}))
    assert payload == summary
    return measurement, summary


def recheck(root):
    """Recheck the parent, negative control, recovery and optional client offline."""
    from check_path_client import ORDER, PROMPT, check_live

    receipt = read(root / "receipt.json")
    mode = receipt["mode"]
    assert mode in ("--offline", "--approved-after", "--approved-read")
    tag, source, sha, run, digest = receipt["measurement"].split(":")
    assert tag == "session" and re.fullmatch(r"tour-[a-f0-9]{32}", source)
    assert re.fullmatch(r"explore-[a-f0-9]{32}", run)
    folder = root / "artifacts" / source
    assert folder.resolve() == folder
    measurement, summary = test_receipt(root, folder, sha, receipt["parent"], run, digest)
    assert measurement == receipt["measurement"]
    cfg = read(root / "setup.json")
    if mode == "--approved-read":
        assert cfg == dict(read_only=True, measurement=measurement)
        check_live(root, READ_PROMPT, [READ], folder.parent / run, summary, digest)
    else:
        assert cfg["read_only"] is False and cfg["after"] == receipt["parent"]
        assert cfg["source"] == source and cfg["sha"] == sha
        assert cfg["approval"] == read(folder.parent / run / "report.json")["approval"]
        if mode == "--approved-after":
            check_live(root, PROMPT, ORDER, folder.parent / run, summary, digest)
        else:
            assert not any((root / f).exists() for f in ("started.json", "client.json"))
    print(mode, "verified 2; detected 1 injected mismatch; restored 2; submissions 0")


def main(root, mode):
    import check_form_agent as sample
    from check_path_client import PROMPT, TOOLS, offline

    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    read_only = mode == "--approved-read"
    sample.HTML = b"""<form><input type=checkbox>
    <input oninput="if(this.value)this.value='0'"></form>"""
    runner = runpy.run_path(str(Path(__file__).resolve().parents[1] / "check-local-agent.py"))
    command = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root)]
    with sample.fixture() as port:
        plan, _ = pin_map(
            Tour(origin=f"http://127.0.0.1:{port}", pages=["/"], discover=True, explore="state-v1")
        )
        folder, _, sha = execute(plan, root / "artifacts", "")
        args = (folder, sha, "forms", 1, "anonymous")
        first = ui_agent.Session(*args, ui_agent.preview(*args)["approval"])
        start = first.call()
        stop = first.call(dict(turn=start["turn"], action="c1"))
        assert stop["reason"] == "budget" and stop["checked"][0]["recovered"]
        after = stop["run"] + ":" + stop["report_sha"]
        second = ui_agent.preview(*args, after=after)
        assert list(second["sharing"]) == ["c2"]
        approval = second["approval"]
        if read_only:
            session = ui_agent.Session(*args, approval, after=after)
            done = session.call(dict(turn=session.call()["turn"], action="c2"))
            assert done["reason"] == "failed"
        else:
            write(
                root / "setup.json",
                dict(
                    source=folder.name,
                    sha=sha,
                    approval=approval,
                    after=after,
                    read_only=False,
                    browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
                ),
            )
            if mode == "--approved-after":
                runner["run_client"](root, command, PROMPT, TOOLS, ui_receipts=True)
            else:
                asyncio.run(offline(command))
    # Close the synthetic server before re-reading or allowing the separate read-only client.
    run = "explore-" + approval.partition(".")[0]
    digest = fingerprint(read(folder.parent / run / "report.json"))
    measurement, _ = test_receipt(root, folder, sha, after, run, digest)
    write(root / "receipt.json", dict(measurement=measurement, parent=after, mode=mode))
    if read_only:
        write(root / "setup.json", dict(read_only=True, measurement=measurement))
        runner["run_client"](root, command, READ_PROMPT, [READ], ui_receipts=True)
    recheck(root)


if __name__ == "__main__" and __debug__:
    if len(sys.argv) != 3:
        raise SystemExit("Use --offline NEW_DIR")
    mode, path = sys.argv[1], Path(sys.argv[2]).resolve()
    if mode == "--serve":
        serve(path)
    elif mode == "--recheck":
        recheck(path)
    elif mode in ("--offline", "--approved-after", "--approved-read"):
        main(path, mode)
    else:
        raise SystemExit("Unknown mode")
