"""Exercise discovery, approval, independent state checks and same-rule repair."""

import json

import pytest
from test_agent_handoff import request
from test_agent_review import service as service
from test_check_pack import invoke
from test_check_pack import link as link
from testos_cli import connection
from testos_cli.main import app
from typer.testing import CliRunner


def test_select_observed_actions(link, monkeypatch):
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)
    args = ["assist", "--project", link.project]
    item = invoke(*args, "--describe")["guide"]["actions"][0]
    assert set(item["methods"]) == {"latency_trace", "reconcile_trace"}
    assert item["requires_review"] and item["execution"] == "NOT_RUN"
    assert item["permissions"] == ["read_files"]
    invoke(*args, "--pick", "a" * 64, expected=2)
    assert not (link.root / "suggestion.json").exists()
    assert invoke(*args, "--pick", item["pick"])["next"] == "review-next"
    assert not link.active()
    (link.project / "testos-checks.json").unlink()
    invoke(*args, "--pick", item["pick"], expected=2)


def compact(link):
    data = request(link)
    recipe = json.loads(data["recipe"])
    for row in recipe["steps"]:
        if "body" in row:
            row["values"] = [row.pop("body")["qty"]]
        expected = row.pop("expect")
        row["expect_at"] = {
            str(i): expected[k] for i, k in enumerate(("id", "qty"), 1) if k in expected
        }
        if row.pop("id_field", None):
            row["id_slot"] = 1
    return dict(data, recipe=recipe)


def test_compact_business_repair(service, monkeypatch, tmp_path):
    link, fx, state = service
    monkeypatch.setattr(connection, "project_link", lambda project: link.root)
    args = ["assist", "--project", str(link.project)]
    draft = compact(link)
    guide = invoke(*args, "--describe")["guide"]
    action = next(a for a in guide["actions"] if a["arguments"]["objective"] == "journey")
    assert invoke(*args, "--pick", action["pick"])["next"] == "supply_recipe"
    assert "write_fixture" in action["permissions"] and "row_diff" in action["evidence"]
    assert guide["journey"]["inline"]["suggested_chains"][0]["operations"] == [1, 2, 3, 2, 4]
    for row in draft["recipe"]["steps"]:
        if "values" in row:
            row["sample_index"] = row.pop("values")[0]
    assert "/things" not in json.dumps(guide)
    runner = CliRunner()
    response = runner.invoke(app, [*args, "--request"], input=json.dumps(draft))
    assert response.exit_code == 0 and not state["log"]
    run = ["review-next", "--connection", str(link.root), "--run"]
    first = runner.invoke(app, run, input="-\ny\ny\ny\n")
    assert first.exit_code == 1, first.output[-500:]
    failure = invoke(*args)["result"]
    assert failure["diagnostic"]["step"] == 2 and fx.matches()
    assert failure["diagnostic"]["checks"]["http_statuses"] == [200]
    assert not failure["diagnostic"]["checks"]["database_matched"]
    assert "persisted effects" in failure["next_step"]
    state["bad"] = False
    assert invoke(*args, "--after-fix", failure["receipt"])["next"] == "review-next"
    assert fx.matches()
    retry = runner.invoke(app, run, input="y\n")
    assert retry.exit_code == 0, retry.output[-500:]
    success = invoke(*args)["result"]
    assert success["parent"] == failure["receipt"] and success["gate"] == "PASS" and fx.matches()
    assert [entry[0] for entry in state["log"]][-4:] == ["POST", "PATCH", "GET", "DELETE"]
    history = invoke(
        "project-history", "--project", link.project, "--html", tmp_path / "results.html"
    )
    assert history["regressions"][0]["failure"] == failure["receipt"]
    html = (tmp_path / "results.html").read_text(encoding="utf-8")
    assert "第 2 步" in html and "HTTP 200" in html and "事务提交" in html
    assert "/things" not in html


def test_generated_inputs_respect_constraints(service):
    from testos_cli import inline_journey
    from testos_cli.local_retest import read, write

    link, fx, state = service
    spec = link.project / "openapi.json"
    contract = read(spec)
    schema = contract["paths"]["/things"]["post"]["requestBody"]["content"]["application/json"][
        "schema"
    ]
    schema["properties"]["qty"].update(minimum=2, maximum=4)
    spec.unlink()
    write(spec, contract)
    data = compact(link)
    recipe = data["recipe"]
    row = recipe["steps"][0]
    row.pop("values")
    row["sample_index"] = 9
    expanded = inline_journey.expand(link.project, json.dumps(recipe), data["asset"])
    assert expanded["steps"][0]["body"] == dict(qty=4)
    assert expanded["steps"][0]["effects"][0]["row"]["qty"] == 3
    for invalid in (False, 0, 1001):
        row["sample_index"] = invalid
        with pytest.raises(ValueError):
            inline_journey.expand(link.project, json.dumps(recipe), data["asset"])
    assert not state["log"] and fx.matches()


def test_trends_require_three_latest_comparable_runs():
    from testos_cli.agent_memory import rising_costs

    rows = [
        dict(rules="a", gate="PASS", receipt=str(i), measurements=dict(metrics=dict(p95_us=i)))
        for i in range(4)
    ]
    assert rising_costs(rows)[0]["values"] == [1, 2, 3]
    rows[1]["rules"] = "b"
    rows[2]["rules"] = "b"
    assert rising_costs(rows) == []
    rows[1]["rules"] = "a"
    rows[2]["rules"] = "a"
    rows[2].pop("measurements")
    assert rising_costs(rows) == []


@pytest.mark.parametrize(
    "step,change",
    [
        (0, {"values": []}),
        (0, {"body": {}}),
        (0, {"expect_at": {"0": 9}}),
        (1, {"id_slot": True}),
        (1, {"id_slot": 2}),
    ],
)
def test_invalid_slots_stop_before_write(service, step, change):
    from testos_cli.inline_journey import expand

    link, fx, state = service
    data = compact(link)
    recipe = data["recipe"]
    recipe["steps"][step].update(change)
    with pytest.raises(ValueError):
        expand(link.project, json.dumps(recipe), data["asset"])
    assert not state["log"] and fx.matches()
