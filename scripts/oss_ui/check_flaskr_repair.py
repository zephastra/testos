"""One isolated source repair on a pinned disposable Flaskr copy. No network by default."""

import asyncio
import hashlib
import json
import os
import re
import runpy
import sys
from datetime import datetime
from pathlib import Path
from threading import Lock

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from testos_cli.browser_case import read_case, replay, survey
from testos_cli.form_check import digest
from testos_cli.local_fixture import Fixture
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint
from testos_cli.ui_agent_policy import Slots, check_slot

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from flaskr_agent import BASE, VERSION, contents, prepare  # noqa: E402

ORDER = ["try_control", "patch_update", "try_control", "get_browser_result"]
FAULT = '(title, post["body"], id)'
ORIGINAL = "(title, body, id)"
PROMPT = """Verify one fictional editor with the testos tools. A new record and its edit
must each show both submitted fields on the listing and in storage. Use try_control()
once. If it reports BLOCK with a binding, diagnose the faulty Python expression and
call patch_update(receipt, expression) once with the returned receipt and your corrected
tuple. Use try_control(receipt) once with the patch receipt for the exact retest.
Finally call get_browser_result() once to read the archived evidence. Use no other
tools or files. Stop on any rejection. Summarize the defect, both checks and cleanup."""
SCOPE = ["create", "update"]


def tree(root):
    app = root / "flaskr"
    return {p.relative_to(app).as_posix(): digest(p) for p in sorted(app.rglob("*")) if p.is_file()}


def configure(root):
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "records")


def initialize(root, live):
    _, key, adapter, rule = prepare(root)
    rule = rule.model_copy(update={"delete": None})
    revision = tree(root)
    path = root / "flaskr/blog.py"
    code = path.read_bytes()
    assert code.count(ORIGINAL.encode()) == 1
    (root / "upstream.py").write_bytes(code)
    path.write_bytes(code.replace(ORIGINAL.encode(), FAULT.encode()))
    (root / "fault.py").write_bytes(path.read_bytes())
    before = tree(root)
    assert before == {**revision, "blog.py": digest(root / "fault.py")} and before != revision
    args = root, key, adapter, rule
    preview = survey(*args)
    assert preview["writes"] == []
    source = survey(*args, preview["approve"])
    assert source["status"] == "READY" and source["evidence"]["recovery"] == "UNCHANGED"
    plan = replay(root, source["ref"])
    assert plan["writes"] == SCOPE and not plan["scope"]["parent"]
    grant = dict(
        version=VERSION,
        require_requests=live,
        upstream=revision,
        before=before,
        source=source["ref"],
        scope=plan["scope"],
        first=plan["approve"],
        fixture=key,
        live=live,
        browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
        runs=2,
        patches=1,
    )
    write(root / "session.json", grant)
    return fingerprint(grant)


def patched(root, expression):
    # Accept data bindings only. No code execution, paths, SQL or key changes from the client.
    if not re.fullmatch(r"\((title|body), (title|body), id\)", expression):
        raise ValueError("Invalid binding")
    original = (root / "fault.py").read_bytes()
    if original.count(FAULT.encode()) != 1:
        raise ValueError("Changed source")
    return original.replace(FAULT.encode(), expression.encode())


def report(root, cfg, parent, revision, token):
    assert tree(root) == revision
    args = root, cfg["source"]
    view = replay(*args, parent=parent)
    assert view["writes"] == SCOPE and view["scope"] == dict(cfg["scope"], parent=parent)
    # The client cannot supply parameters, approve a new plan or choose its own parent.
    result = replay(*args, token or view["approve"], parent)
    ref = result["ref"]
    saved = read_case(root, ref)
    assert saved["scope"] == view["scope"] and tree(root) == revision
    assert restored(root, cfg)
    return dict(ref=ref, revision=fingerprint(revision))


def restored(root, cfg):
    fixture = Fixture(root, cfg["fixture"])
    return (
        fixture.matches()
        and not fixture.pending.exists()
        and contents(root / "seed.sqlite") == BASE
    )


def observation(row, ticket):
    checks = row["result"]["checks"]
    result = dict(
        gate=row["status"],
        recovery=row["evidence"]["recovery"],
        create=[checks["create.saved_text"], checks["create.visible_result"]],
        update=[checks["update.saved_text"], checks["update.visible_result"]],
        order=["storage", "listing"],
        receipt=ticket,
    )
    if (
        not row["scope"]["parent"]
        and result["gate"] == "BLOCK"
        and result["create"] == ["PASS", "PASS"]
        and result["update"] == ["BLOCK", "BLOCK"]
        and checks["request_trace"] == checks["update.response"] == "PASS"
        and checks["update.other_rows"] == checks["update.submitted"] == "PASS"
    ):
        result.update(
            binding=FAULT,
            columns=["title", "body", "id"],
            context="title and body are submitted locals, post is the previous row, id is fixed.",
        )
    return result


def patch_reply(change):
    return dict(changed=True, receipt=fingerprint(change)[:24])


def serve(root, pin):
    cfg = read(root / "session.json")
    assert fingerprint(cfg) == pin and tree(root) == cfg["before"]
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = cfg["browsers"]
    slots = Slots(root, pin, 2)
    server = FastMCP("TestOS")
    lock = Lock()

    def run(receipt):
        with lock:
            second = bool(receipt)
            index = 2 if second else 1
            if second:
                patch = read(root / "change.json")
                assert receipt == patch_reply(patch)["receipt"]
                revision = {**cfg["before"], "blog.py": patch["after"]}
                parent = read(root / "run1.json")["ref"]
                assert patch["parent"] == parent
            else:
                revision, parent = cfg["before"], ""
            decision = dict(index=index, parent=parent, revision=fingerprint(revision))
            item = slots.run(
                index,
                decision,
                lambda: report(root, cfg, parent, revision, "" if second else cfg["first"]),
            )
            write(root / f"run{index}.json", item)
            return observation(read_case(root, item["ref"]), fingerprint(item)[:24])

    @server.tool()
    async def try_control(receipt: str = "") -> dict:
        """Run the approved create/edit check. Omit receipt first. Retest with patch receipt."""
        try:
            return await asyncio.to_thread(run, receipt)
        except Exception:
            return {"status": "REJECTED"}

    @server.tool()
    def patch_update(receipt: str, expression: str) -> dict:
        """Replace the faulty tuple once. Use (name, name, id) with title or body as names."""
        with lock:
            try:
                item = read(root / "run1.json")
                row = read_case(root, item["ref"])
                assert receipt == fingerprint(item)[:24] and restored(root, cfg)
                assert "binding" in observation(row, receipt) and tree(root) == cfg["before"]
                assert digest(root / "fault.py") == cfg["before"]["blog.py"]
                payload = patched(root, expression)
                change = dict(
                    parent=item["ref"],
                    expression=expression,
                    before=cfg["before"]["blog.py"],
                    after=hashlib.sha256(payload).hexdigest(),
                )
                write(root / "change.json", change)
                path = root / "flaskr/blog.py"
                with (root / "candidate.py").open("xb") as out:
                    out.write(payload)
                (root / "candidate.py").replace(path)
                assert digest(path) == change["after"]
                return patch_reply(change)
            except Exception:
                return {"status": "REJECTED"}

    @server.tool()
    def get_browser_result() -> dict:
        """Recheck both archived runs and restoration, with no execution."""
        try:
            return verify(root)[0]
        except Exception:
            return {"status": "REJECTED"}

    server.run(transport="stdio")


def verify(root):
    cfg = read(root / "session.json")
    slots = read(root / "slots.json")
    start = datetime.fromisoformat(slots["start"])
    assert slots["count"] == 2 and slots["pin"] == fingerprint(fingerprint(cfg))
    patch = read(root / "change.json")
    assert cfg["version"] == VERSION and restored(root, cfg)
    assert cfg["runs"] == 2 and cfg["patches"] == 1
    assert cfg["scope"]["rule"]["delete"] is None
    assert digest(root / "fault.py") == patch["before"] == cfg["before"]["blog.py"]
    assert digest(root / "upstream.py") == cfg["upstream"]["blog.py"]
    assert cfg["before"] == {**cfg["upstream"], "blog.py": patch["before"]}
    assert patched(root, ORIGINAL) == (root / "upstream.py").read_bytes()
    assert patched(root, patch["expression"]) == (root / "flaskr/blog.py").read_bytes()
    candidate = {**cfg["before"], "blog.py": patch["after"]}
    assert tree(root) == candidate and digest(root / "harness.py") == cfg["scope"]["adapter_sha"]
    observations, parent, samples = [], "", []
    for index, revision in enumerate([cfg["before"], candidate], 1):
        item = read(root / f"run{index}.json")
        assert item["revision"] == fingerprint(revision)
        decision = dict(index=index, parent=parent, revision=item["revision"])
        assert read(root / f"{index:03}-claim.json")["decision"] == decision
        check_slot(root, index, slots["pin"], start, decision, item)
        row = read_case(root, item["ref"])
        assert row["scope"] == dict(cfg["scope"], parent=parent)
        assert row["scope"]["source"] == cfg["source"] and row["result"]["release"] == "UNDECIDED"
        assert row["evidence"]["recovery"] == "RESTORED"
        assert [step["operation"] for step in row["evidence"]["steps"]] == SCOPE
        samples.append([step["body"] for step in row["evidence"]["steps"]])
        observations.append(observation(row, fingerprint(item)[:24]))
        if index == 1:
            assert cfg["first"] == row["id"] + "." + fingerprint(
                dict(id=row["id"], scope=row["scope"])
            )
            assert patch["parent"] == item["ref"] and "binding" in observations[0]
        parent = item["ref"]
    assert samples[0] == samples[1]
    summary = dict(
        original=observations[0]["gate"],
        retest=observations[1]["gate"],
        restored=True,
        identical_inputs=True,
        linked=True,
        release="UNDECIDED",
    )
    return summary, [observations[0], patch_reply(patch), observations[1], summary]


async def control(root, args, wrong):
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == set(ORDER)

        async def call(tool, **kw):
            res = await client.call_tool(tool, kw)
            assert not res.isError
            return json.loads(res.content[0].text)

        denied = dict(status="REJECTED")
        assert await call(ORDER[1], receipt="", expression=ORIGINAL) == denied
        before = await call(ORDER[0])
        assert "binding" in before, before
        assert await call(ORDER[0], receipt="invalid") == denied
        kwargs = dict(
            receipt=before["receipt"], expression="(title, title, id)" if wrong else ORIGINAL
        )
        assert await call(ORDER[1], **dict(kwargs, expression="(title, body, 0)")) == denied
        patch = await call(ORDER[1], **kwargs)
        assert patch.get("changed")
        assert await call(ORDER[1], **kwargs) == denied
        after = await call(ORDER[0], receipt=patch["receipt"])
        result = await call(ORDER[3])
        assert await call(ORDER[0], receipt=patch["receipt"]) == denied
        assert [before, patch, after, result] == verify(root)[1]


def check(root):
    summary, replies = verify(root)
    cfg = read(root / "session.json")
    result = dict(
        summary,
        client="codex" if cfg["live"] else "scripted",
        upstream_restored=tree(root) == cfg["upstream"],
    )
    if cfg["live"]:
        started = read(root / "started.json")
        trace = read(root / "client.json")
        assert started["prompt_sha"] == hashlib.sha256(PROMPT.encode()).hexdigest()
        assert trace["completed"] and trace["exit"] == 0 and started["ui_receipts"] is True
        assert trace["calls"] == [dict(tool=k, complete=True) for k in ORDER]
        assert trace["reply_sha"] == [fingerprint(reply) for reply in replies]
        if cfg.get("require_requests") or "tool_metadata" in started or "request_sha" in trace:
            requests = trace["request_sha"]
            assert requests[0] in (fingerprint({}), fingerprint({"receipt": ""}))
            assert requests[1:] == [
                fingerprint(
                    dict(
                        receipt=replies[0]["receipt"],
                        expression=read(root / "change.json")["expression"],
                    )
                ),
                fingerprint(dict(receipt=replies[1]["receipt"])),
                fingerprint({}),
            ]
            result.update(requests_matched=4)
        clean = (
            trace["events"] == ORDER
            and not trace.get("other")
            and all(trace.get(k) == [] for k in ("attempts", "extra", "errors", "diagnostics"))
        )
        result.update(
            replies_matched=4,
            extra_attempts=len(trace["attempts"]),
            error_events=len(trace["errors"]),
            strict_client="EXPECTED_EVENTS"
            if clean and result.get("requests_matched") == 4
            else "REVIEW",
        )
    print(json.dumps(result), flush=True)
    return result


def main(mode, root):
    configure(root)
    if mode in ("--recheck", "--strict"):
        result = check(root)
        if mode == "--strict" and (
            result.get("strict_client") != "EXPECTED_EVENTS"
            or result["retest"] != "PASS"
            or not result["upstream_restored"]
        ):
            raise SystemExit(2)
        return
    live = mode in ("--codex", "--codex-metadata")
    pin = initialize(root, live)
    args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root), pin]
    if live:
        runner = runpy.run_path(str(HERE.parent / "check-local-agent.py"))
        runner["run_client"](
            root,
            args,
            PROMPT,
            list(dict.fromkeys(ORDER)),
            ui_receipts=True,
            tool_metadata=mode == "--codex-metadata",
        )
    else:
        asyncio.run(control(root, args, mode == "--wrong"))
    result = check(root)
    assert result["retest"] == ("BLOCK" if mode == "--wrong" else "PASS")
    assert result["upstream_restored"] == (mode != "--wrong")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if len(sys.argv) == 4 and sys.argv[1] == "--serve":
        directory = Path(sys.argv[2]).resolve(strict=True)
        configure(directory)
        serve(directory, sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] in {
        "--offline",
        "--wrong",
        "--codex",
        "--codex-metadata",
        "--recheck",
        "--strict",
    }:
        main(sys.argv[1], Path(sys.argv[2]).resolve())
    else:
        raise SystemExit(
            "Use --offline, --wrong, --codex or --codex-metadata with NEW_DIR,"
            " or --recheck / --strict with DIR"
        )
