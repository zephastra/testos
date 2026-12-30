import asyncio
import json
import tomllib

import pytest
from test_agent_review import review, suggest
from test_agent_review import service as service_fixture
from test_check_pack import invoke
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
        codex = tomllib.loads((folder / "codex.toml").read_text("utf8"))
        assert spec == codex["mcp_servers"]["testos"]
        return StdioServerParameters(**spec)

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


def test_receipt_review_does_not_issue_grants_or_replay(service, tmp_path, monkeypatch):
    link, fx, state = service
    args = ["handoff", "--connection", link.root, "--review"]
    invoke(*args, expected=2)
    suggest(link, **request(link))
    review(link, ["-", "y", "y", "y"])
    invoke(*args, expected=2)
    assert not state["log"] and link.inspect()["state"] == "AVAILABLE"
    failed = link.run()
    previous = link.active().root
    state["bad"] = False
    suggest(link, "propose_retest")
    review(link, ["y"])
    assert link.inspect()["previous"] == failed["receipt"]
    passed = link.run()
    dest = tmp_path / "forbidden"
    invoke(*args, "--role", "reviewer", "--out", dest, expected=2)
    assert not dest.exists()
    grant = link.active().grant
    result = invoke(*args)
    assert not result["truncated"] and result["release"] == "UNDECIDED"
    assert result["execution"] == result["client_session"] == "NOT_RUN"
    first, last = result["runs"]
    assert first["receipt"] == last["parent"] == failed["receipt"]
    assert first["gate"] == "BLOCK" and first["rules"] == last["rules"]
    assert last["receipt"] == passed["receipt"] and last["gate"] == "PASS"
    assert all(k not in json.dumps(result) for k in ("things", "qty", "spec.md", grant))
    assert fx.matches() and len(state["log"]) == 6 and link.active().grant == grant
    monkeypatch.setattr(agent_handoff, "REVIEW_LIMIT", 1)
    short = invoke(*args)
    assert short["truncated"] and short["runs"] == [last]
    monkeypatch.setattr(agent_handoff, "REVIEW_LIMIT", 8)
    # A prior result file alone cannot prove that the linked run was authorized.
    (previous / "claimed.json").write_text("{}")
    invoke(*args, expected=2)


@pytest.mark.parametrize("change", [{"tests": 4}, {"failed": []}, {"suite": "b" * 64}])
def test_uncertain_counts_are_not_combined(change):
    row = dict(status="ASSERTION", tests=3, failed=["a" * 12], suite="a" * 64)
    case = dict(status="BLOCK", unstable=False, runs=[row, dict(row, **change)])
    result = agent_handoff.project_counts(dict(changed=False, cases=[case]))
    assert result == dict(tests=0, failed=0, unverified_groups=1)
