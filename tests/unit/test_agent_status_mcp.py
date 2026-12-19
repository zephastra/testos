"""Exercise the CLI over real, time-bounded JSON-RPC pipes."""

import json
import subprocess
import sys
from pathlib import Path
from threading import Timer

import pytest
from testos_cli.agent_commands import trial
from testos_cli.agent_hook import agent_status, disconnect


@pytest.mark.parametrize("bind", [False, True])
def test_local_status_stdio(tmp_path: Path, bind: bool) -> None:
    pytest.importorskip("mcp")
    root = tmp_path / "trusted project"
    args = [sys.executable, "-I", "-m", "testos_cli.main", "mcp"]
    if bind:
        trial(root, "codex")
        args.extend(["--project", str(root)])
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf8"
    ) as proc:
        assert proc.stdin and proc.stdout
        watchdog = Timer(40, proc.kill)
        watchdog.start()
        try:

            def send(method, params, identifier=None):
                message = {"jsonrpc": "2.0", "method": method, "params": params}
                if identifier is not None:
                    message["id"] = identifier
                proc.stdin.write(json.dumps(message) + "\n")
                proc.stdin.flush()
                if identifier is not None:
                    line = proc.stdout.readline()
                    assert line, f"Missing response to {method}"
                    response = json.loads(line)
                    assert response["id"] == identifier and "error" not in response, response
                    return response["result"]

            send(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "testos-unit", "version": "1"},
                },
                1,
            )
            send("notifications/initialized", {})
            tools = {item["name"]: item for item in send("tools/list", {}, 2)["tools"]}
            name = "get_local_status"
            if not bind:
                assert name not in tools
                return
            assert not tools[name]["inputSchema"]["properties"]
            assert tools[name]["annotations"]["readOnlyHint"]

            def query(i):
                result = send("tools/call", {"name": name, "arguments": {}}, i)
                assert not result.get("isError"), result
                return json.loads(result["content"][0]["text"])

            current = query(3)
            assert current["current_gate"] == "BLOCK"
            assert current["checked_at_event"] == "manual"
            assert current["snapshot"] == agent_status(root)["snapshot"]
            assert "last" not in current and "project" not in current
            assert "checkout.py" not in json.dumps(current)
            (root / "checkout.py").write_text("def eligible(n): return n > 10000\n")
            stale = query(4)
            assert stale["status"] == "STALE" and stale["current_gate"] is None
            policy = root / ".git/testos-agent/policy.json"
            data = json.loads(policy.read_text())
            data["rule"]["comparison"] = ">="
            policy.write_text(json.dumps(data))
            assert query(5)["status"] == "CONFIG_CHANGED"
            disconnect(root)
            assert query(6)["status"] == "DISCONNECTED"
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=8)
            finally:
                if proc.poll() is None:
                    proc.kill()
                watchdog.cancel()
