import json
from xml.etree import ElementTree

import pytest
from test_agent_review import review, suggest
from testos_cli import connection, trace_check
from testos_cli.local_retest import write
from testos_cli.main import app
from typer.testing import CliRunner


def api(typ):
    schema = dict(type="object", required=["total"], properties={"total": {"type": typ}})
    response = {"content": {"application/json": {"schema": schema}}}
    return dict(openapi="3.0.0", paths={"/total": {"get": {"responses": {"200": response}}}})


def P(x, y):
    return dict(x=x, y=y)


world = dict(
    frame="world-mm",
    start=P(0, 0),
    target=P(10, 0),
    ticks=2,
    tick_ms=1000,
    max_speed_mm_s=10,
    clearance_mm=1,
    obstacles=[P(5, 0)],
)


def moves(*deltas):
    return dict(frame="world-mm", tick_ms=1000, deltas=list(deltas))


def replies(*keys):
    return dict(closed=True, requests=[dict(key="A", result="ok")] * 2, commits=list(keys))


cases = [
    ("motion", world, moves(P(10, 0), P(0, 0)), moves(P(5, 4), P(5, -4)), "simulation_deviation"),
    (
        "idempotency",
        dict(attempts=["A", "A"]),
        replies("A", "A"),
        replies("A"),
        "idempotency_mismatch",
    ),
    ("api_shape", api("integer"), api("string"), api("integer"), "api_shape_change"),
]


@pytest.mark.parametrize("kind,ref,bad,good,category", cases)
def test_trace_cycle(tmp_path, monkeypatch, kind, ref, bad, good, category):
    root = tmp_path / "fixture"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    connection.start(tmp_path / "link", root)
    link = connection.operator(tmp_path / "link")
    path = root / "testos.json"
    plan = dict(
        format="trace-check/1",
        kind=kind,
        limit=0,
        reference="reference.json",
        candidate="trace.json",
    )
    write(path, plan)
    write(root / "reference.json", ref)
    candidate = root / "trace.json"
    write(candidate, bad)
    assert any(
        item["objective"] == "trace" for item in link.inspect_project()["recommended_checks"]
    )
    assert suggest(link, objective="trace")["status"] == "DRAFT"
    review(link, ["y", "y"])
    link.inspect()
    failed = link.run()
    assert failed["gate"] == "BLOCK"
    assert connection.explain(failed)["category"] == category
    candidate.write_text(json.dumps(good))
    suggest(link, tool="propose_retest")
    review(link, ["y"])
    pin = link.active().ticket["plan_pin"]
    args = ["ci-check", "--connection", str(link.root), "--plan-pin", pin, "--junit"]
    for status, errors in [(0, "0"), (2, "1")]:
        result = CliRunner().invoke(app, args)
        assert result.exit_code == status, (result.output, result.exception)
        assert ElementTree.fromstring(result.output).get("errors") == errors
    assert link.inspect_project()["history"]["regressions"][0]["failure"] == failed["receipt"]
    candidate.write_text("{}")
    assert link.analyze_changes()["regression_review"]["candidates"][0]["reason"] == "changed_trace"
    scope = trace_check.Limits.model_validate(plan)
    assert trace_check.verdict(scope, trace_check.observe(scope, ref, {})) == "INCONCLUSIVE"
    (root / "reference.json").write_text("{}")
    assert link.analyze_changes()["regression_review"]["candidates"][0]["reason"] == "scope_changed"


@pytest.mark.parametrize("value", ["", "invalid", "a" * 65, "a" * 64 + "\n", "<secret>"])
def test_no_green_report_without_receipt(value):
    from testos_cli.ci_check import junit_summary

    doc = ElementTree.fromstring(junit_summary("PASS", value))
    assert doc.attrib["errors"] == "1" and doc.find(".//system-out") is None


def test_project_market(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    link = tmp_path / "link"
    connection.start(link, root)

    def search(query):
        result = CliRunner().invoke(app, ["plugins", "search", query, "--connection", str(link)])
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    simulation = search("仿真")
    assert {m["id"] for m in simulation} == {"motion_trace", "mujoco_trace"}
    assert all(not m["installable"] and m["plan"]["unit"] == "mm" for m in simulation)
    (broker,) = search("kafka observer")
    assert broker["preview_action"] == "install" and broker["manifest"]["protocol"] == "observer/1"
    assert not search("nonexistent") and not list(root.iterdir())
    assert len(search("trace")) >= 7


def test_independent_junit_oracle(tmp_path, monkeypatch):
    from testos_cli.ci_check import junit_summary

    root = tmp_path / "producer"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    (root / "expected.csv").write_text(
        "case,errors,failures\nvalid,0,0\nmissing,1,0\ninvalid,1,0\nblocked,0,1\nunknown,1,0\n"
    )
    write(
        root / "testos.json",
        dict(
            reference="expected.csv",
            export="actual.csv",
            rules=dict(
                kind="csv-export",
                columns={"case": "string", "errors": "integer", "failures": "integer"},
                unique=["case"],
            ),
        ),
    )
    connection.start(tmp_path / "link", root)
    link = connection.operator(tmp_path / "link")
    rows = ["case,errors,failures"]
    for name, gate, receipt in [
        ("valid", "PASS", "a" * 64),
        ("missing", "PASS", ""),
        ("invalid", "PASS", "not-a-digest"),
        ("blocked", "BLOCK", "b" * 64),
        ("unknown", "INCONCLUSIVE", ""),
    ]:
        doc = ElementTree.fromstring(junit_summary(gate, receipt))
        rows.append(f"{name},{doc.attrib['errors']},{doc.attrib['failures']}")
    (root / "actual.csv").write_text("\n".join(rows) + "\n")
    preview = connection.publish(link, None, False, None, False)
    connection.publish(link, None, False, preview["approval_digest"], False)
    link.inspect()
    assert link.run()["gate"] == "PASS"


def test_incomplete_or_changed_input(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    connection.start(tmp_path / "link", root)
    link = connection.operator(tmp_path / "link")
    assert suggest(link, objective="trace")["status"] == "NEEDS_INPUT"
    review(link, [], False)
    write(
        root / "testos.json",
        dict(
            format="trace-check/1",
            kind="motion",
            limit=0,
            reference="reference.json",
            candidate="trace.json",
        ),
    )
    write(root / "reference.json", world)
    write(root / "trace.json", moves(P(5, 4), P(5, -4)))
    assert suggest(link, objective="trace")["status"] == "DRAFT"
    (root / "trace.json").write_text(json.dumps(moves(P(5, 4))))
    review(link, [], False)
    assert link.active() is None
    suggest(link, objective="trace")
    review(link, ["y", "y"])
    link.inspect()
    assert link.run()["gate"] == "INCONCLUSIVE"
    assert not link.inspect_project()["history"]["regressions"]


def test_motion():
    from testos_cli.offline_methods import motion

    assert not motion(world, moves(P(10, 0)), 0)["complete"]
    assert motion(world, moves(P(0, 1), P(10, 0)), 1)["collision_steps"] == 1
    assert motion(world, moves(P(0, 12), P(10, -12)), 0)["speed_violations"] == 2
