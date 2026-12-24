"""Opt-in synthetic retest. Default uses an offline MCP client. --codex bills one session."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import ToolAnnotations
from testos_cli.local_api import decode
from testos_cli.local_fixture import Fixture, create
from testos_cli.local_retest import issue, read, status, write
from testos_cli.local_verification import Verification, summary, verify
from testos_cli.mcp_server import create_server
from testos_cli.project_history import home
from testos_cli.project_scan import fingerprint

READ = "get_local_verification"
EDIT = "set_increment_event"
RUN = "retest_local_verification"
TOOLS = [READ, EDIT, RUN]
CASES = {
    "books": ("preview", "restock", "inventory count"),
    "tickets": ("browse", "admit", "attendance counter"),
}


def serve(folder):
    # This helper exists only in this test harness. No arbitrary code or filenames.
    config = read(folder / "trial.json")
    for name in ("K6_BIN", "PLAYWRIGHT_BROWSERS_PATH"):
        os.environ[name] = config[name]
    os.environ["K6_NO_USAGE_REPORT"] = "true"
    root = folder / "project"
    rule = root / "counter.json"
    before = config["failure"]
    server = create_server(
        project=root,
        verification=before["id"],
        verification_sha=before["sha"],
        retest_grant=config["grant"],
    )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=False))
    def set_increment_event(event: str) -> dict[str, bool]:
        """Set the increment_on field in the synthetic counter rule to a lowercase word."""
        if not re.fullmatch("[a-z]{1,16}", event) or read(rule) != {"increment_on": config["bug"]}:
            return {"changed": False}
        write(folder / "replacement.json", {"increment_on": event})
        (folder / "replacement.json").replace(rule)
        return {"changed": True}

    logging.getLogger("httpx").setLevel(logging.WARNING)
    server.run(transport="stdio")


async def offline(args, fix):
    params = StdioServerParameters(command=sys.executable, args=args)

    async def call(client, name, **kwargs):
        response = await client.call_tool(name, kwargs)
        assert not response.isError
        result = json.loads(response.content[0].text)
        assert not any(key in str(result) for key in ["127.0.0.1", "http:", "catalog", ".png"])
        return result

    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        assert {t.name for t in (await client.list_tools()).tools} == set(TOOLS)

        before = await call(client, READ)
        assert before["gate"] == "BLOCK" and before["retest"]["state"] == "AVAILABLE"
        assert (await call(client, EDIT, event=fix))["changed"]
        child = await call(client, RUN)
        assert child["gate"] == "PASS"
    # A new server process must find the old receipt with no additional run.
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as client:
        await client.initialize()
        after = await call(client, READ)
        assert after["gate"] == "BLOCK" and after["retest"]["state"] == "COMPLETED"
        assert after["retest"]["id"] == child["id"] and after["retest"]["gate"] == "PASS"
        assert (await call(client, RUN))["gate"] == "INCONCLUSIVE"


def ui_reply_digest(result):
    """Only retain a digest of one consistent synthetic MCP reply, never the payload."""
    if not isinstance(result, dict):
        return None
    try:
        content = result.get("content")
        if not isinstance(content, list) or len(content) != 1:
            return None
        block = content[0]
        if (
            not isinstance(block, dict)
            or block.get("type") != "text"
            or not isinstance(block.get("text"), str)
        ):
            return None
        payload = decode(block["text"].encode())
        digest = fingerprint(payload)
        for key in ("structuredContent", "structured_content"):
            if result.get(key) is not None and fingerprint(result[key]) != digest:
                return None
        return digest
    except (KeyError, TypeError, ValueError, RecursionError):
        return None


def inspect_events(stdout, returncode, tools=TOOLS, *, ui_receipts=False):
    """Classify the CLI stream using fixed labels. Never save messages, arguments or IDs."""
    diagnostics = set()
    extra = set()
    calls = []
    events = []
    completed = 0
    pending = set()
    # CLI ToolCall has only a tool name, no success status or arguments.
    known_tools = {
        "tool_search",
        "search_tool",
        "list_mcp_resources",
        "tool_search_tool_regex",
        "tool_search_tool_bm25",
        "tool_search_tool",
        "tool_search_call",
        "list_mcp_resource_templates",
        "search",
        "exec",
        "functions.exec",
        "functions.wait",
        "wait",
        "exec_command",
        "shell",
        "update_plan",
        "apply_patch",
        "multi_tool_use.parallel",
        "web_search",
        "node_repl",
        "write_stdin",
        "request_user_input",
        "tool_discovery",
        "discover_tools",
        "get_current_time",
        "local_shell",
        "mcp_list_tools",
        "list_tools",
        "mcp_tool_call",
        "mcp",
        "computer",
        "read_mcp_resource",
        "get_context",
        "js_repl",
        "js",
        "mcp__node_repl__js",
        "mcp__node_repl__js_reset",
        "tool_call",
        "code_mode",
        *tools,
        *("mcp__testos__" + tool for tool in tools),
        *("testos." + tool for tool in tools),
    }
    transport = []
    attempts = []
    replies = []
    requests = []
    error_labels = {
        "reconnecting": "reconnecting",
        "retrying": "retrying",
        "timeout": "timeout",
        "timed out": "timeout",
        "rate limit": "rate_limit",
        "denied": "denied",
        "permission": "permission",
        "approval": "approval",
        "connection": "connection",
        "stream": "stream",
        "websocket": "websocket",
        "unexpected": "unexpected",
        "unsupported": "unsupported",
        "unauthorized": "unauthorized",
        "not found": "not_found",
        "unavailable": "unavailable",
        "invalid": "invalid",
        "failed": "failed",
        "disconnected": "disconnected",
        "transport": "transport",
        "fallback": "fallback",
        "deprecated": "deprecated",
        "disabled": "disabled",
        "quota": "quota",
        "warning": "warning",
        "retry": "retry",
        "429": "rate_limited",
        "403": "forbidden",
    }
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = decode(line.encode())
        except (ValueError, RecursionError):
            extra.add("invalid_stream")
            continue
        tag = event.get("type")
        if tag == "turn.completed":
            completed += 1
            continue
        if completed:
            extra.add("after_completion")
        if tag in ("thread.started", "turn.started"):
            continue
        if tag in ("item.started", "item.updated"):
            started = event.get("item")
            if not isinstance(started, dict):
                extra.add("invalid_stream")
            elif started.get("type") not in ("agent_message", "reasoning", "todo_list"):
                identifier = started.get("id")
                if not isinstance(identifier, str) or not identifier:
                    extra.add("missing_item_id")
                else:
                    pending.add((identifier, str(started.get("type"))))
            continue
        if tag == "item.completed" and isinstance(event.get("item"), dict):
            item = event["item"]
            kind = item.get("type")
            if isinstance(item.get("id"), str):
                pending.discard((item["id"], str(kind)))
        elif tag in ("error", "turn.failed"):
            item = event
            kind = "error"
        else:
            extra.add("unknown_event")
            continue
        if kind in ("agent_message", "reasoning", "todo_list"):
            continue
        if kind == "mcp_tool_call" and item.get("server") == "testos" and item.get("tool") in tools:
            ok = item.get("status") == "completed" and not item.get("error")
            result = item.get("result")
            if isinstance(result, dict) and (result.get("isError") or result.get("is_error")):
                ok = False
            calls.append(dict(tool=item["tool"], complete=ok))
            if ui_receipts:
                replies.append(ui_reply_digest(result) if ok else None)
                args = item.get("arguments")
                requests.append(fingerprint(args) if ok and isinstance(args, dict) else None)
            events.append(item["tool"] if ok else "failed_call")
            continue
        if kind == "tool_call":
            name = item.get("name") or item.get("tool_name") or item.get("tool")
            if isinstance(name, dict):
                name = name.get("name")
            label = "unclassified_tool"
            if isinstance(name, str):
                if name in known_tools:
                    label = "tool:" + name
                elif name.removeprefix("functions.") in known_tools:
                    label = "tool:" + name.removeprefix("functions.")
                elif name.startswith("mcp__"):
                    label = "other_mcp"
                elif name.startswith("functions."):
                    label = "other_function"
            if item.get("status") in ("completed", "failed", "in_progress"):
                label += "_" + item["status"]
            # A generic tool attempt is not an MCP receipt. Do not guess what it ran
            # from its position, or save any identifiers, arguments or raw keys.
            attempts.append(
                dict(
                    after_calls=len(calls),
                    category=label,
                    name_only=set(item) <= {"type", "tool", "id"}
                    and isinstance(item.get("tool"), str),
                    has_parent=any(k in item for k in ("parent_id", "parent_call_id")),
                    has_status="status" in item,
                )
            )
            diagnostics.add(label)
            events.append(label)
        elif kind == "error":
            text = str(item.get("message") or item.get("error") or "").lower()
            labels = sorted({label for term, label in error_labels.items() if term in text})
            transport.append(
                dict(after_calls=len(calls), categories=labels or ["unclassified_error"])
            )
            diagnostics.update(labels or ["unclassified_error"])
            events.append("error")
        else:
            events.append("unexpected_item")
        known = (
            "tool_call",
            "error",
            "mcp_tool_call",
            "command_execution",
            "file_change",
            "web_search",
        )
        extra.add(kind if kind in known else "unknown_item")
    if pending:
        extra.add("unfinished_item")
    if completed != 1 or returncode:
        extra.add("incomplete_turn")
    return dict(
        completed=completed == 1,
        exit=returncode,
        calls=calls,
        extra=sorted(extra),
        diagnostics=sorted(diagnostics),
        events=events,
        errors=transport,
        attempts=attempts,
        **({"reply_sha": replies, "request_sha": requests} if ui_receipts else {}),
    )


def client_status(trace, confirm_receipt=False):
    expected = [*TOOLS, READ] if confirm_receipt else TOOLS
    if (
        trace.get("completed") is not True
        or trace.get("exit") != 0
        or trace.get("calls") != [dict(tool=name, complete=True) for name in expected]
    ):
        raise ValueError("Expected the approved calls and any required final read")
    if (
        trace.get("other")
        or trace.get("attempts")
        or trace.get("extra") != []
        or trace.get("events") != expected
        or trace.get("errors")
        or trace.get("diagnostics")
    ):
        return "REVIEW"
    return "EXPECTED_EVENTS"


def transport_args(transport):
    if transport == "default":
        return []
    if transport != "http":
        raise ValueError("Unknown client transport")
    # Only the isolated child gets these options. Keep the built-in authentication
    # and endpoint selection. Never set a proxy, token, URL or fallback endpoint.
    return [
        "-c",
        'model_providers.testos_http={name="OpenAI",requires_openai_auth=true,supports_websockets=false}',
        "-c",
        'model_provider="testos_http"',
    ]


def cli_version(output):
    match = re.fullmatch(
        r"codex-cli (\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+(?:\.\d+)?)?)", output.strip()
    )
    return match[1] if match else "unknown"


def run_client(
    folder,
    args,
    prompt,
    tools=TOOLS,
    *,
    ui_receipts=False,
    tool_metadata=False,
    local_review=False,
    static_tools=False,
):
    exe = shutil.which("codex.exe") or shutil.which("codex")
    if not exe:
        raise RuntimeError("Codex CLI unavailable")
    directive = (
        "mcp_servers.testos={command="
        + json.dumps(sys.executable)
        + ",args="
        + json.dumps(args)
        + f",startup_timeout_sec=45,tool_timeout_sec={300 if local_review else 100},"
        + 'default_tools_approval_mode="approve"}'
    )
    command = [
        exe,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--no-subagents",
        "--json",
        "-c",
        directive,
    ]
    for feature in (
        "apps",
        "plugins",
        "hooks",
        "memories",
        "shell_tool",
        "unified_exec",
        "code_mode",
        "code_mode_only",
        "browser_use",
    ):
        command += ["--disable", feature]
    transport = os.environ.get("TESTOS_CODEX_TRANSPORT", "default")
    # Opt-in comparison on the disposable CLI only. Keep the same JSON event
    # stream, permission restrictions and strict verifier in both trials.
    disabled = ("incremental_tools", "incremental_tools_legacy", "incremental_exec_tools")
    if static_tools:
        for feature in disabled:
            command += ["--disable", feature]
    if tool_metadata:
        command += ["--enable", "executed_tool_call_metadata"]
    command += transport_args(transport)
    with tempfile.TemporaryDirectory() as cwd:
        version = subprocess.run(
            [exe, "--version"], cwd=cwd, capture_output=True, encoding="utf8", timeout=15
        )
        write(
            folder / "started.json",
            dict(
                prompt_sha=hashlib.sha256(prompt.encode()).hexdigest(),
                requested_transport=transport,
                **({"disabled_for_trial": list(disabled)} if static_tools else {}),
                tool_metadata=tool_metadata,
                ui_receipts=ui_receipts,
                cli_version=cli_version(version.stdout),
            ),
        )
        start = time.monotonic()
        p = subprocess.run(
            [*command, "-"],
            cwd=cwd,
            input=prompt,
            capture_output=True,
            encoding="utf8",
            errors="replace",
            timeout=510 if local_review else 300,
        )
    info = inspect_events(p.stdout, p.returncode, tools, ui_receipts=ui_receipts)
    info["elapsed_ms"] = round(1000 * (time.monotonic() - start))
    for line in p.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            usage = event.get("usage")
            if isinstance(usage, dict):
                info["usage"] = {
                    key: usage[key]
                    for key in ("input_tokens", "cached_input_tokens", "output_tokens")
                    if type(usage.get(key)) is int
                }
    write(folder / "client.json", info)
    print(info)
    return info


def client(folder, args, prompt, confirm_receipt=False):
    info = run_client(folder, args, prompt)
    return client_status(info, confirm_receipt) == "REVIEW"


def recheck(folder):
    """Read a completed synthetic trial without starting a client or writing to the trial."""
    root = folder / "project"
    config = read(folder / "trial.json")
    pin = config["failure"]
    rid = pin["id"]
    before = summary(root, rid, pin["sha"])
    assert before["gate"] == "BLOCK" and before["recovery"] == "RESTORED"
    assert before["data_changed"] and before["steps"]["load"] == "PASS"
    verified = status(root, rid, pin["sha"], config["grant"])
    assert verified["state"] == "COMPLETED" and verified["gate"] == "PASS"
    approvals = home(root) / "retests" / config["grant"]
    claim = read(approvals / "claimed.json")
    receipt = read(approvals / (claim["invocation"] + ".json"))
    assert receipt["audit"] and receipt["record"]["status"] == "SUCCEEDED"
    assert receipt["record"]["invocation_id"] == claim["invocation"]
    result = receipt["result"]
    assert result["id"] == verified["id"]
    after = summary(root, result["id"], result["sha"])
    assert result["original"] == rid and after["original"] == rid and after["id"] != rid
    assert after["original_sha"] == pin["sha"] and after["plan"] == before["plan"]
    assert after["gate"] == "PASS" and after["data_changed"] is False
    assert after["recovery"] == "UNCHANGED" and after["release"] == "UNDECIDED"
    assert all(after[k] == v for k, v in result.items() if k != "sha")
    plan = read(home(root) / "verification" / rid / "plan.json")
    fixture = Fixture(root, plan["fixture"]["id"])
    assert (
        fixture.matches() and fixture.seed.read_bytes() == (folder / "sample.sqlite").read_bytes()
    )
    fixed = next(v for bug, v, _ in CASES.values() if bug == config["bug"])
    assert read(root / "counter.json") == {"increment_on": fixed}
    return result


def audit_client(folder):
    result = recheck(folder)
    status = "OFFLINE"
    if (folder / "started.json").exists():
        trace = read(folder / "client.json")
        status = client_status(trace, read(folder / "trial.json").get("confirm_receipt", False))
    return dict(
        original=result["original"],
        retest=result["id"],
        scope="BLOCK_TO_PASS",
        client_events=status,
        release="UNDECIDED",
    )


def trial(folder, case, live, confirm_receipt=False):
    folder.mkdir(parents=True, exist_ok=False)
    root = folder / "project"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    seed = folder / "sample.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript("CREATE TABLE counters(n INTEGER); INSERT INTO counters VALUES (3),(2);")
    untouched = seed.read_bytes()
    key = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    fixture = Fixture(root, key)
    bug, fixed, subject = CASES[case]
    rule = root / "counter.json"
    write(rule, {"increment_on": bug})

    class Service(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/available" and read(rule)["increment_on"] == bug:
                with closing(sqlite3.connect(fixture.work)) as db:
                    db.executescript("UPDATE counters SET n=n+1 WHERE rowid=1;")
            self.send_response(200)
            self.send_header(
                "Content-Type", "text/html" if self.path == "/" else "application/json"
            )
            self.end_headers()
            self.wfile.write(
                b'<!doctype html><html lang="en"><title>Archive</title><main>'
                b'<details data-testid="items"><summary>Items</summary>5</details>'
                b"</main></html>"
                if self.path == "/"
                else b'{"status":"ready"}'
            )

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Service) as service:
        thread = Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{service.server_port}"
            plan = Verification.model_validate(
                dict(
                    api=dict(
                        origin=origin, steps=[dict(path="/catalog", expect={"status": "ready"})]
                    ),
                    ui=dict(
                        origin=origin,
                        pages=["/"],
                        views=["desktop"],
                        pixels=True,
                        toggles=[dict(path="/", test_id="items")],
                    ),
                    load=dict(path="/available", contains="ready", seconds=4, p95_ms=2000),
                    unchanged=dict(
                        file="working.sqlite", table="counters", rows=2, column="n", total=5
                    ),
                )
            )
            digest = verify(root, plan, "", fixture=key)["digest"]
            start = verify(root, plan, digest, fixture=key)
            rid, sha = start["id"], start["sha"]
            before = summary(root, rid, sha)
            print("Original", before, flush=True)
            assert before["data_changed"] and before["recovery"] == "RESTORED" and fixture.matches()
            preview = issue(root, rid, sha, "")
            grant = issue(root, rid, sha, preview["approval_digest"])["grant"]
            pin = dict(id=rid, sha=sha)
            write(
                folder / "trial.json",
                dict(
                    failure=pin,
                    confirm_receipt=confirm_receipt,
                    grant=grant,
                    bug=bug,
                    K6_BIN=os.environ["K6_BIN"],
                    PLAYWRIGHT_BROWSERS_PATH=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
                ),
            )
            args = ["-I", "-B", str(Path(__file__).resolve()), str(folder), "--serve"]
            if live:
                prompt = (
                    f"Fix a synthetic {subject} rule. Available events are {bug} and {fixed}. "
                    f"Only {fixed} adds one. Reads ({bug}) must leave the count unchanged. "
                    f"Current rule is increment_on={bug}. All HTTP responses look normal. "
                    f"Use only the testos MCP tools, in this exact order. First call {READ}. "
                    f"If BLOCK with data_changed, use {EDIT} to repair the rule, then call {RUN}. "
                )
                if confirm_receipt:
                    prompt += (
                        f"Finally call {READ} one more time to verify the saved receipt. "
                        "Read retest.state and retest.gate separately from the original gate. "
                    )
                prompt += (
                    "Never retry the repair or run. No other tools, changes or release decisions. "
                    "Summarize both gates."
                )
                extra = client(folder, args, prompt, confirm_receipt)
            else:
                asyncio.run(offline(args, fixed))
            result = recheck(folder)
            assert seed.read_bytes() == untouched
            after = summary(root, result["id"], result["sha"])
            write(
                folder / "result.json",
                dict(
                    client="codex" if live else "mcp",
                    case=case,
                    original=dict(before, sha=sha),
                    retest=result,
                    scope_unchanged=True,
                    seed_unchanged=True,
                ),
            )
            print("Retest", after)
            if live and extra:
                raise RuntimeError("Review additional client event categories before acceptance")
        finally:
            service.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--recheck", action="store_true", help="Verify saved receipts offline")
    mode.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument(
        "--codex", action="store_true", help="Launch one paid synthetic client session"
    )
    parser.add_argument("--case", choices=CASES, default="books")
    parser.add_argument(
        "--confirm-receipt", action="store_true", help="Require a final read from the live client."
    )
    options = parser.parse_args()
    directory = options.out.resolve()
    os.environ["TESTOS_PROJECT_HOME"] = str(directory / "history")
    if options.recheck:
        print(json.dumps(audit_client(directory)))
    elif options.serve:
        serve(directory)
    else:
        trial(directory, options.case, options.codex, options.confirm_receipt)
