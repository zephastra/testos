"""Controlled storage fault on the local Notes fixture. No browser or oracle overrides."""

import importlib
import os
import runpy
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from testos_cli.browser_case import read_case, replay
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint as sha

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_flaskr_blind import verify_client  # noqa: E402
from flaskr_worktree import Edit, install, staged  # noqa: E402
from site_fixtures import NOTES_REVISION, notes_files  # noqa: E402

PUBLIC = (
    "notes/models.py",
    "notes/views.py",
    "notes/forms.py",
    "notes/templates/notes/note_detail.html",
    "notes/templates/notes/note_form.html",
)
FAULT = '\n\n    def clean_content(self):\n        return self.cleaned_data["content"][:-1]\n'
TOOLS = ["inspect_failure", "stage_patch"]
PROMPT = """Use the two TestOS tools only. Call inspect_failure once. New notes should
preserve all entered text. Diagnose the failed checks using the public source.
Call stage_patch once with edits (path, old, new) to correct the defect at its source.
Use exact unique text replacements and keep unrelated validation intact.
No commands. Do not alter the tests. The local operator runs the frozen test plan."""


def snapshots(root):
    # Build the disclosure from a hash-pinned public archive, never from the running tree.
    files = notes_files(root)
    base = {name: files[name] for name in PUBLIC}
    faulty = dict(base)
    faulty["notes/forms.py"] += FAULT
    return base, faulty


def disclosure(root, ref):
    failure = read_case(root, ref)
    checks = failure["result"]["checks"]
    assert failure["status"] == "BLOCK" and checks["create.saved_text"] == "BLOCK"
    assert checks["request_trace"] == checks["cleanup"] == "PASS"
    return dict(
        status="BLOCK",
        checks={k: v for k, v in checks.items() if k.startswith("create.")},
        sources=snapshots(root)[1],
    )


def serve(root, ref):
    mcp = FastMCP("TestOS")
    packet = disclosure(root, ref)
    seen = False

    @mcp.tool()
    def inspect_failure() -> dict:
        """Read redacted check outcomes and the public application files for diagnosis."""
        nonlocal seen
        seen = True
        return packet

    @mcp.tool()
    def stage_patch(edits: list[Edit]) -> dict:
        """Propose exact replacements in the inspected files. The proposal cannot run code."""
        if not seen:
            return dict(status="NOT_RUN")
        try:
            files = packet["sources"]
            staged(files, edits, set(files), prefix="notes/")
            proposal = dict(edits=[e.model_dump() for e in edits])
            write(root / "diagnosis/proposal.json", proposal)
            return dict(status="DRAFT", sha=sha(proposal))
        except Exception:
            return dict(status="REJECTED")

    mcp.run(transport="stdio")


def review(root, ref, live):
    folder = root / "diagnosis"
    packet = disclosure(root, ref)
    base, faulty = snapshots(root)
    proposal = read(folder / "proposal.json")
    receipt = None
    if live:
        receipt = verify_client(
            folder,
            PROMPT,
            [
                (TOOLS[0], sha({}), sha(packet)),
                (TOOLS[1], sha(proposal), sha(dict(status="DRAFT", sha=sha(proposal)))),
            ],
        )
    fixed = staged(
        faulty, [Edit.model_validate(e) for e in proposal["edits"]], set(faulty), prefix="notes/"
    )
    # Only the pinned original or the reviewed identity transformation can ever be loaded.
    key = "notes/forms.py"
    allowed = [base[key], base[key] + FAULT.replace("[:-1]", "")]
    if any(fixed[k] != base[k] for k in base if k != key) or fixed[key].rstrip() not in {
        s.rstrip() for s in allowed
    }:
        raise ValueError("Unreviewed proposal retained as data. No execution.")
    return fixed, receipt


def reload_forms():
    from django.urls import clear_url_caches

    for module in ("notes.forms", "notes.views", "notes.urls"):
        importlib.reload(sys.modules[module])
    clear_url_caches()


def verify_repair(root, clean):
    records = read(root / "repair.json")
    live = read(root / "records.json")["live"]
    failure = read_case(root, records["failure"])
    after = read_case(root, records["retest"])
    fixed, receipt = review(root, records["failure"], live)
    control = read_case(root, clean["run"])
    assert clean == read(root / "control.json") and clean["revision"] == NOTES_REVISION
    assert records["failure"] == read(root / "diagnosis/failure.json")["ref"]
    assert control["status"] == "PASS" and after["status"] == "PASS"
    assert failure["scope"] == control["scope"]
    assert after["scope"] == dict(control["scope"], parent=records["failure"])
    assert records["candidate"] == sha(fixed)
    assert records["requests"] == failure["evidence"]["requests"] + after["evidence"]["requests"]
    for item in (failure, after):
        assert item["evidence"]["recovery"] == "RESTORED"
        assert item["result"]["checks"]["request_trace"] == "PASS"
    assert len(failure["evidence"]["steps"]) == 1
    assert failure["result"]["checks"]["create.visible_result"] == "BLOCK"
    assert len(after["evidence"]["steps"]) == 2
    runs = (control, failure, after)
    posts = sum(req["method"] == "POST" for item in runs for req in item["evidence"]["requests"])
    assert posts == sum(len(item["evidence"]["steps"]) for item in runs)
    base, _ = snapshots(root)
    assert all((root / path).read_bytes() == text.encode() for path, text in base.items())
    return dict(
        control=clean,
        injected=True,
        failure=records["failure"],
        retest=records["retest"],
        source=control["scope"]["source"],
        repair_client=receipt,
        diagnosis=sha(fixed),
        states=[item["status"] for item in runs],
        restored_runs=sum(item["evidence"]["recovery"] == "RESTORED" for item in runs),
        submissions=posts,
        requests=clean["requests"] + len(records["requests"]),
    )


def repair_trial(root, clean, copy, trace):
    live = read(root / "records.json")["live"]
    source = read_case(root, clean["run"])["scope"]["source"]
    base, faulty = snapshots(root)
    folder = root / "diagnosis"
    folder.mkdir()
    write(root / "control.json", clean)
    start = len(trace)
    current = base
    try:
        install(root, base, faulty, prefix="notes/")
        current = faulty
        reload_forms()
        ticket = replay(root, source)
        failure = replay(root, source, ticket["approve"])
        ref = failure["ref"]
        print("Injected fault", failure["status"], failure["evidence"]["recovery"], flush=True)
        write(folder / "failure.json", dict(ref=ref))
        disclosure(root, ref)
        assert copy.matches() and not copy.pending.exists()
        if live:
            runner = runpy.run_path(str(HERE.parent / "check-local-agent.py"))
            args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root), ref]
            runner["run_client"](folder, args, PROMPT, TOOLS, ui_receipts=True, static_tools=True)
        else:
            write(
                folder / "proposal.json",
                dict(edits=[dict(path="notes/forms.py", old=FAULT, new="")]),
            )
        fixed, _ = review(root, ref, live)
        install(root, faulty, fixed, prefix="notes/")
        current = fixed
        reload_forms()
        preview = replay(root, source, parent=ref)
        after = replay(root, source, preview["approve"], parent=ref)
        write(
            root / "repair.json",
            dict(failure=ref, retest=after["ref"], candidate=sha(fixed), requests=trace[start:]),
        )
        assert copy.matches() and not copy.pending.exists()
    finally:
        install(root, current, base, prefix="notes/")
        reload_forms()
    proof = verify_repair(root, clean)
    write(root / "summary.json", proof)
    return proof


if __name__ == "__main__":
    if not __debug__ or sys.argv[1] != "--serve":
        raise SystemExit("Run through check_local_site.py")
    root = Path(sys.argv[2]).resolve()
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "records")
    serve(root, sys.argv[3])
