"""A real HTTP service writes a disposable database. Keep client-facing evidence anonymous."""

import json

from test_agent_monitors import feed
from test_agent_review import review, suggest
from test_agent_review import service as service_fixture
from testos_cli import observer_plugins, repair_context
from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner

service = service_fixture


def draft(link, observe=None):
    (link.project / "spec.md").write_text(
        "Create a row at three, set it to nine, verify and remove it."
    )
    dep = dict(path="/things/{id}", source=1, id_field="id", allowed_id=7)

    def effect(change, qty):
        return [dict(table="things", change=change, row=dict(num=7, qty=qty))]

    steps = [
        dict(
            method="POST",
            path="/things",
            body=dict(qty=3),
            expect=dict(id=7),
            effects=effect("insert", 3),
        ),
        dict(
            method="PATCH",
            **dep,
            body=dict(qty=9),
            expect=dict(qty=9),
            effects=effect("update", 9),
            observe=observe,
        ),
        dict(method="GET", **dep, expect=dict(id=7, qty=9)),
        dict(method="DELETE", **dep, expect=dict(id=7), effects=effect("delete", 9)),
    ]
    path = link.project / "testos-journey.json"
    (link.project / "code.py").write_text("def unchanged(): return 3")
    write(path, dict(document="spec.md", line=1, steps=steps, sources=["code.py"]))
    return path


def test_journey(service):
    link, fx, state = service
    assert suggest(link, objective="journey")["status"] == "NEEDS_INPUT"
    draft(link)
    assert link.inspect_project()["guide"]["choices"][0]["arguments"] == dict(objective="journey")
    proposal = suggest(link, objective="journey")
    assert proposal["writes"] == 3 and "/things" not in json.dumps(proposal)
    review(link, ["outputs", "y", "y", "y"])
    assert not state["log"]
    assert link.inspect()["state"] == "AVAILABLE"
    failed = link.run()
    assert failed["gate"] == "BLOCK" and failed["diagnostic"]["step"] == 2
    assert failed["diagnostic"]["reason"] == "database"
    assert failed["stages"][0]["steps"][2]["status"] == "NOT_RUN"
    assert fx.matches() and "/things" not in json.dumps(failed)
    context = repair_context.evidence(link, failed["receipt"])
    assert context["failure_step"] == 2 and context["unrun_steps"] == [3, 4]
    assert context["differences"][0]["mismatched_columns"]
    state["bad"] = False
    suggest(link, "propose_retest")
    review(link, ["y"])
    assert link.inspect()["previous"] == failed["receipt"]
    assert link.run()["gate"] == "PASS" and fx.matches()
    assert len(state["log"]) == 6
    (link.project / "code.py").write_text("def unchanged(): return 4")
    suggestions = link.analyze_changes()["regression_review"]["candidates"]
    assert suggestions[0]["reason"] == "changed_journey_source"
    assert "code.py" not in json.dumps(suggestions)
    (link.project / "spec.md").write_text("Behavior changed.")
    assert link.analyze_changes()["regression_review"]["candidates"][0]["reason"] == "scope_changed"
    suggest(link, "propose_retest")
    review(link, ["y"], False)
    assert len(state["log"]) == 6


def test_legacy_readback(service, tmp_path):
    from testos_cli import agent_plan
    from testos_cli.project_scan import fingerprint

    link, _, _ = service
    draft(link)
    suggest(link, objective="journey")
    review(link, ["-", "y", "y", "y"])
    link.inspect()
    link.run()
    folder = link.active().folder
    old = tmp_path / "legacy"
    old.mkdir()
    approval = read(folder / "approval.json")
    assert all("correlate" not in step for step in approval["spec"]["journey"]["steps"])
    del approval["pins"]["journey"]["proof"], approval["pins"]["journey"]["correlation"]
    flow = read(folder / "flow.json")
    del flow["snapshots"]
    for row in flow["steps"]:
        row.pop("action", None)
        row.pop("http_ms", None)
    report = read(folder / "receipt.json")
    report["approval"] = fingerprint(approval)
    report["sources"]["flow"]["sha"] = fingerprint(flow)
    del report["facts"]["journey"]
    report["facts"]["stages"][0]["steps"] = flow["steps"]
    for name, data in (("approval", approval), ("receipt", report), ("flow", flow)):
        write(old / (name + ".json"), data)
    assert agent_plan.verified(old, fingerprint(report)) == approval


def test_observers(service, tmp_path):
    link, fx, state = service
    state["bad"] = False
    draft(link, "websocket")
    assert suggest(link, objective="journey")["missing"] == ["reviewed_observer_profile"]
    with feed() as (port, messages):
        messages.extend(['{"size":-1}', '{"size":9}', None])
        observer_plugins.manage(link.project, "install", "websocket_observer")
        profile = tmp_path / "monitor.json"
        write(
            profile,
            dict(
                mode="websocket",
                port=port,
                path="/events",
                fields=dict(size="integer"),
                bounds=dict(size=dict(minimum=0)),
            ),
        )
        assert (
            CliRunner()
            .invoke(
                app, ["setup-monitor", str(profile), "--connection", str(link.root)], input="y\n"
            )
            .exit_code
            == 0
        )
        for i, gate in enumerate(("BLOCK", "PASS", "INCONCLUSIVE")):
            if not i:
                assert suggest(link, objective="journey")["observations"] == ["websocket"]
                review(link, ["-", "y", "y", "y"])
            else:
                suggest(link, "propose_retest")
                review(link, ["y"])
            link.inspect()
            result = link.run()
            assert result["gate"] == gate
            assert result["stages"][0]["steps"][1]["observer"]["gate"] == gate
            assert fx.matches() and "/events" not in json.dumps(result)
        assert not messages and len(state["log"]) == 8


def test_guard(service):
    link, fx, state = service
    path = draft(link)
    good = read(path)
    for extra in [
        dict(body=dict(qty=True)),
        dict(path="/other"),
        dict(effects=[]),
        dict(allowed_id=42),
        dict(source=3),
        dict(workers=4),
        dict(expect=dict(qty="9")),
        dict(observe="unknown"),
    ]:
        invalid = read(path)
        invalid["steps"][1].update(extra)
        path.unlink()
        write(path, invalid)
        assert suggest(link, objective="journey")["status"] == "NEEDS_INPUT"
        path.unlink()
        write(path, good)
    suggest(link, objective="journey")
    review(link, ["-", "y", "n"], False)
    assert not state["log"] and fx.matches()
    (link.project / "spec.md").write_text("New terms")
    review(link, ["-", "y", "y", "y"], False)
    assert not state["log"]


def test_schema_plugin(service):
    import pytest

    pytest.importorskip("schemathesis")
    link, _, state = service
    args = ["schema-samples", "--project", str(link.project), "--operation", "1", "--limit", "3"]
    cli = CliRunner()
    path = link.project / "openapi.json"
    contract = read(path)
    spec = contract["paths"]["/things"]["post"]["requestBody"]["content"]["application/json"][
        "schema"
    ]
    spec["properties"]["qty"].update(minimum=2, maximum=4)
    spec["properties"]["label"] = dict(type="string", minLength=2, maxLength=5)
    spec["required"].append("label")
    path.unlink()
    write(path, contract)
    out = cli.invoke(app, args)
    assert out.exit_code == 0, (out.output, out.exception)
    result = json.loads(out.output)
    assert result["execution"] == "NOT_RUN"
    assert 1 <= len(result["samples"]) <= 3
    for obj in result["samples"]:
        assert 2 <= obj["qty"] <= 4 and 2 <= len(obj["label"]) <= 5
    assert result == json.loads(cli.invoke(app, args).output)
    assert cli.invoke(app, [*args, "--operation", "2"]).exit_code == 2
    assert not state["log"]


def test_journey_mcp(service):
    draft(service[0])
    exercise_mcp(service)


def exercise_mcp(service, linked=False):
    import asyncio
    import os

    import pytest
    from testos_cli import connection

    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    link, fx, state = service
    connection.setup(link.project, link.root)
    profile = read(link.root / "workbuddy.json")["mcpServers"]["testos"]

    profile["env"] = {
        **profile.get("env", {}),
        "TESTOS_PROJECT_HOME": os.environ["TESTOS_PROJECT_HOME"],
    }

    async def exchange():
        async with (
            stdio_client(StdioServerParameters(**profile)) as io,
            ClientSession(*io) as client,
        ):
            await client.initialize()

            async def call(name, **args):
                result = await client.call_tool(name, args)
                assert not result.isError, result
                data = result.content[0].text
                assert "/things" not in data and "spec.md" not in data
                return json.loads(data)

            assert (await call("propose_test_plan", objective="journey"))["status"] == "DRAFT"
            assert not state["log"]
            review(link, ["-", "y", "y", "y"])
            await call("inspect_test")
            before = await call("run_test")
            assert before["gate"] == "BLOCK", before
            assert (await call("test_result"))["receipt"] == before["receipt"]
            if linked:
                assert before["diagnostic"]["observations"]["duplicates"] == 1
                assert (await call("propose_retest"))["state"] == "RECOVERY_REQUIRED"
                state["reset"]()
                fx.recover(fx.recover("")["digest"])
                state["fault"] = "delay"
            assert (await call("propose_retest"))["original"] == before["receipt"]
            state["bad"] = False
            review(link, ["y"])
            assert (await call("inspect_test"))["previous"] == before["receipt"]
            after = await call("run_test")
            assert after["gate"] == "PASS"
            assert after["retest_delta"]["previous_gate"] == "BLOCK"
            assert (await call("run_test"))["receipt"] == after["receipt"]

    asyncio.run(exchange())
    assert fx.matches() and len(state["log"]) == (5 if linked else 6)


def test_declared_http_status_and_drift(service):
    from testos_cli import journey

    link, fx, state = service
    path = draft(link)
    config = journey.guide(link.project)["configuration"]
    assert config["database"] == "sqlite" and not config["live_access_checked"]
    data = read(path)
    data["steps"][0]["status"] = 201
    path.write_text(json.dumps(data))
    assert suggest(link, objective="journey")["status"] == "NEEDS_INPUT"
    data["steps"][0]["status"] = 200
    path.write_text(json.dumps(data))
    assert suggest(link, objective="journey")["status"] == "DRAFT"
    assert not state["log"] and fx.matches()
    review(link, ["-", "y", "y", "y"])
    link.inspect()
    assert link.run()["gate"] == "BLOCK"
    state["bad"] = False
    suggest(link, "propose_retest")
    review(link, ["y"])
    link.inspect()
    assert link.run()["gate"] == "PASS"
    contract = link.project / "openapi.json"
    updated = read(contract)
    updated["info"] = {"title": "new contract", "version": "2"}
    contract.write_text(json.dumps(updated))
    assert link.analyze_changes()["regression_review"]["candidates"][0]["reason"] == "scope_changed"


def test_identity_uses_only_server_text():
    import pytest
    from testos_cli.correlation import matches

    assert matches(1, "1", server=True)
    assert not matches(1, "01", server=True)
    assert not matches(1, "1", server=False)
    assert not matches(1, 1, server=True)
    with pytest.raises(ValueError):
        matches(True, "True", server=True)
