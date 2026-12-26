"""Opt-in offline package check using synthetic data and three local stdio profiles."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def smoke(base, examples=False):
    source = base / "source"
    source.mkdir(parents=True)
    link = base / "review"

    def cli(*argv, inputs=None):
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-m", "testos_cli.main", *argv, "--connection", link],
            capture_output=True,
            input=inputs,
            timeout=90,
        )
        if proc.returncode:
            raise ValueError(proc.returncode)
        if not inputs:
            return json.loads(proc.stdout)

    cli("setup", "--project", source)
    checks = cli("check-connection")
    assert checks["status"] == "READY" and len(checks["profiles"]) == 3
    print("profiles", checks["profiles"], "tools", checks["tool_count"])
    clients = [
        json.loads((link / "workbuddy.json").read_bytes())["mcpServers"]["testos"],
        tomllib.loads((link / "codex.toml").read_text("utf8"))["mcp_servers"]["testos"],
        json.loads((link / "openclaw.json").read_bytes())["mcp"]["servers"]["testos"],
    ]

    async def invoke(i, *actions):
        clients[i].setdefault("env", {})["TESTOS_PROJECT_HOME"] = os.environ["TESTOS_PROJECT_HOME"]
        async with (
            stdio_client(StdioServerParameters(**clients[i])) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            for tool, args in actions:
                response = await client.call_tool(tool, args)
                assert not response.isError
                body = response.content[0].text
                assert all(s not in body for s in ("credit.py", "invoice.py", str(base)))
                report = json.loads(body)
        return report

    if examples:
        module = source / "logic.py"
        module.write_text("def eligible(n): return n>=20\n")
        info = await invoke(0, ("inspect_project", {}))
        choice = info["guide"]["choices"][0]["arguments"]
        assert choice == dict(objective="examples", target=1)
        suggestion = await invoke(1, ("propose_test_plan", choice))
        assert suggestion["selected"]["probes"] == 6
        cli("review-next", inputs=b"REQ-09\n[false,false,true,false,false,false]\ny\ny\n")
        actions = (("inspect_test", {}), ("run_test", {}))
        failure = await invoke(2, *actions)
        assert failure["gate"] == "BLOCK"
        assert cli("repair-context")["failures"][0]["input"] == [20]
        module.write_text("def eligible(n): return n>20\n")
        await invoke(1, ("propose_retest", {}))
        cli("review-next", inputs=b"y\n")
        fixed = await invoke(0, *actions)
        assert fixed["gate"] == "PASS"
        reuse = cli("project-profile")["guide"]["choices"][0]["arguments"]
        assert reuse["objective"] == "reuse"
        await invoke(2, ("propose_test_plan", reuse))
        cli("review-next", inputs=b"y\n")
        replay = await invoke(2, *actions)
        assert replay["gate"] == "PASS"
        print("examples", failure["receipt"], fixed["receipt"], replay["receipt"], flush=True)
        (source / "behavior.md").write_text("More than twenty units are required.\n")
        (source / "testos-rule.json").write_text(
            json.dumps(
                dict(
                    document="behavior.md",
                    line=1,
                    check=dict(
                        kind="cases",
                        source="logic.py",
                        function="eligible",
                        samples=[
                            dict(args=[19], expected=False, range=[0, 19, 20]),
                            dict(args=[21], expected=True),
                        ],
                    ),
                )
            )
        )
        module.write_text("def eligible(n): return n>=20\n")
        discovery = await invoke(0, ("inspect_project", {}))
        choice = discovery["guide"]["choices"][0]["arguments"]
        assert choice == {"objective": "contract"}
        suggestion = await invoke(1, ("propose_test_plan", choice))
        assert suggestion["status"] == "DRAFT", suggestion
        cli("review-next", inputs=b"y\ny\ny\n")
        failed = await invoke(2, *actions)
        assert (
            failed["gate"] == "BLOCK" and failed["diagnostic"]["failure_positions"][0]["case"] == 2
        )
        assert "behavior.md" not in json.dumps(failed)
        module.write_text("def eligible(n): return n>20\n")
        await invoke(0, ("propose_retest", {}))
        cli("review-next", inputs=b"y\n")
        repaired = await invoke(1, *actions)
        assert repaired["gate"] == "PASS"
        print("contract", failed["receipt"], repaired["receipt"], flush=True)
        return

    (source / "README.md").write_text("Credit must match the approved total.\n")
    for name in ("invoice", "credit"):
        (source / (name + ".py")).write_text("def total():\n    return 4\n")
        (source / ("test_" + name + ".py")).write_text(
            f"from {name} import total\n\ndef test_total():\n    assert total()==4\n"
        )
    (source / "credit.py").write_text("def total():\n    return 3\n")
    direct = cli("plan-project", "--goal", "credit")
    assert direct["local_tests"] == ["test_credit.py"] and not direct["saved"]
    args = [("inspect_test", {}), ("run_test", {})]
    hints = await invoke(0, ("inspect_project", {}))
    assert "requirement" in [x["objective"] for x in hints["recommended_checks"]], hints
    proposal = await invoke(0, ("propose_test_plan", {"objective": "requirement", "rule": 1}))
    assert proposal["selected"] == proposal["omitted"] == 1, proposal
    print("chosen", proposal["selected_tests"], flush=True)
    cli("review-next", inputs=b"y\ny\n")
    failure = await invoke(1, *args)
    assert failure["gate"] == "BLOCK", failure
    print("failure", failure["receipt"], flush=True)
    context = cli("repair-context")
    assert context["failures"][0]["test_definition_lines"] == [3]
    (source / "credit.py").write_text("def total():\n    return 4\n")
    retest = await invoke(2, ("propose_retest", {}))
    assert retest["original"] == failure["receipt"]
    cli("review-next", inputs=b"y\n")
    fixed = await invoke(2, *args)
    assert fixed["gate"] == "PASS", fixed
    print("recheck", fixed["receipt"], flush=True)
    memory = await invoke(0, ("inspect_project", {}))
    assert memory["history"]["project_defects"][0]["state"] == "verified_retest"
    changes = await invoke(0, ("propose_test_plan", {"objective": "changes"}))
    assert changes["selected"] == 2, changes
    cli("review-next", inputs=b"y\ny\n")
    assert (await invoke(0, *args))["gate"] == "PASS"
    (source / "invoice.py").write_text("def total():\n    return 2\n")
    impact = await invoke(0, ("analyze_changes", {}))
    assert impact["baseline"] == "verified_full_pass" and impact["selected"] == 1, impact
    changes = await invoke(2, ("propose_test_plan", {"objective": "changes"}))
    assert changes["selected_tests"] == [2], changes
    cli("review-next", inputs=b"y\ny\n")
    result = await invoke(1, *args)
    assert result["gate"] == "BLOCK"
    print("incremental", result["receipt"], result["gate"], changes["selected_tests"])


with tempfile.TemporaryDirectory() as d:
    os.environ["TESTOS_PROJECT_HOME"] = str(Path(d) / "history")
    asyncio.run(smoke(Path(d).resolve()))
    asyncio.run(smoke(Path(d).resolve() / "expressions", True))
