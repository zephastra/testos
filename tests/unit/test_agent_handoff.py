import asyncio
import json
import os

import pytest
from test_agent_review import review, suggest
from test_agent_review import service as service_fixture
from testos_cli import agent_handoff
from testos_cli.local_retest import read
from testos_cli.main import app
from typer.testing import CliRunner

service = service_fixture


def request(link):
    (link.project / "spec.md").write_text("Create item 7 at three, set to nine, verify and delete.")
    catalog = link.inspect_project()["guide"]["journey"]["inline"]
    assert "/things" not in json.dumps(catalog)

    def effects(change, n):
        return [dict(table="things", change=change, row=dict(num=7, qty=n))]

    dep = dict(source=1, id_field="id")
    rows = [
        dict(op=1, body=dict(qty=3), expect=dict(id=7), effects=effects("insert", 3)),
        dict(op=3, **dep, body=dict(qty=9), expect=dict(qty=9), effects=effects("update", 9)),
        dict(op=2, **dep, expect=dict(qty=9, id=7)),
        dict(op=4, **dep, expect=dict(id=7), effects=effects("delete", 9)),
    ]
    return dict(
        objective="journey", asset=catalog["asset"], recipe=json.dumps(dict(line=1, steps=rows))
    )


def test_bad_input_and_contract_replacement(service):
    link, fx, state = service
    args = request(link)
    for recipe in [
        '{"line":1,"line":2}',
        args["recipe"].replace('"op": 1', '"op": 99'),
        args["recipe"].replace('"qty": 3', '"qty": "email@example.invalid"'),
    ]:
        assert suggest(link, **dict(args, recipe=recipe))["status"] == "NEEDS_INPUT"
        assert "example.invalid" not in (link.root / "suggestion.json").read_text()
    assert suggest(link, **args)["status"] == "DRAFT"
    doc = link.project / "openapi.json"
    doc.write_text(doc.read_text().replace("/things", "/other"))
    review(link, [], False)
    assert not state["log"] and fx.matches() and not link.active()


def test_roles(service, tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    link, fx, state = service
    args = request(link)
    counter = 0

    def role_profile(role):
        nonlocal counter
        counter += 1
        folder = tmp_path / str(counter)
        result = CliRunner().invoke(
            app, ["handoff", "--connection", str(link.root), "--role", role, "--out", str(folder)]
        )
        assert result.exit_code == 0, (result.output, result.exception)
        spec = read(folder / "workbuddy.json")["mcpServers"]["testos"]
        assert spec == read(folder / "openclaw.json")["mcp"]["servers"]["testos"]
        assert (folder / "codex.toml").exists()
        return StdioServerParameters(
            **spec, env={"TESTOS_PROJECT_HOME": os.environ["TESTOS_PROJECT_HOME"]}
        )

    async def invoke(role, calls):
        results = []
        async with stdio_client(role_profile(role)) as io, ClientSession(*io) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == agent_handoff.TOOLS[role]
            # Check server-side enforcement even if a client ignores the advertised tools.
            if role != "runner":
                forbidden = await session.call_tool("run_test", {})
                assert (
                    forbidden.isError
                    or json.loads(forbidden.content[0].text)["state"] == "UNVERIFIED"
                )
            for name, params in calls:
                response = await session.call_tool(name, params)
                results.append(json.loads(response.content[0].text))
        return results

    def run(role, *calls):
        return asyncio.run(
            invoke(role, [(name, args if name == "propose_test_plan" else {}) for name in calls])
        )

    scope = agent_handoff.binding(link, "planner")
    info, proposal = run("planner", "inspect_project", "propose_test_plan")
    assert proposal["status"] == "DRAFT"
    choice = next(
        row for row in info["guide"]["actions"] if row["arguments"]["objective"] == "journey"
    )
    assert choice["arguments"]["asset"] == args["asset"] and choice["requires_review"]
    assert "write_fixture" in choice["permissions"] and "row_diff" in choice["evidence"]
    assert not state["log"] and not (link.project / "testos-journey.json").exists()
    review(link, ["-", "y", "y", "y"])
    with pytest.raises(ValueError):
        agent_handoff.validate(link, "planner", scope)
    assert run("reviewer", "inspect_test")[0]["state"] == "AVAILABLE"
    assert not state["log"] and link.result()["state"] == "AVAILABLE"
    results = run("runner", "run_test", "inspect_test", "run_test")
    assert results[0]["state"] == "INSPECT_FIRST"
    failure = results[-1]
    assert failure["gate"] == "BLOCK" and failure["diagnostic"]["step"] == 2
    scope = agent_handoff.binding(link, "repair")
    assert run("repair", "test_result", "propose_retest")[-1]["original"] == failure["receipt"]
    state["bad"] = False
    review(link, ["y"])
    with pytest.raises(ValueError):
        agent_handoff.validate(link, "repair", scope)
    assert run("runner", "inspect_test", "run_test")[-1]["gate"] == "PASS"
    checked = run("reviewer", "test_result")[-1]
    assert checked["retest_delta"]["previous_gate"] == "BLOCK" and len(state["log"]) == 6
    assert checked["previous_result"]["receipt"] == failure["receipt"]
    assert checked["previous_result"]["gate"] == "BLOCK"
    assert agent_handoff.brief(link)["previous_result"] == checked["previous_result"]
    assert fx.matches() and agent_handoff.brief(link)["parent"] == failure["receipt"]
