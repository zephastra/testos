"""Acceptance cases use the same audited proposal and local approval as an assistant."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from testos_cli import agent_review, connection, monitors, observer_plugins, repair_context
from testos_cli.agent_proposal import PROPOSAL
from testos_cli.guided import Reads
from testos_cli.local_retest import write
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.fixture()
def link(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    root = tmp_path / "app"
    root.mkdir()
    connection.start(tmp_path / "link", root)
    return connection.operator(tmp_path / "link")


def submit(link, tool="propose_test_plan", **options):
    if not options and tool == "propose_test_plan":
        options = dict(objective="contract")
    reader = Reads(link.root, {tool: getattr(link, tool)}, schemas={"propose_test_plan": PROPOSAL})
    reply = reader.read(tool, options)
    agent_review.remember(link, tool, options, reply, reader.last_audit)
    return reply


def approve(link, answers="y\ny\ny\n"):
    out = CliRunner().invoke(app, ["review-next", "--connection", str(link.root)], input=answers)
    assert out.exit_code == 0, (out.output, out.exception)
    assert link.run()["state"] == "INSPECT_FIRST"
    assert link.inspect()["state"] == "AVAILABLE"
    return link.run()


def rules(link):
    root = link.project
    (root / "spec.md").write_text(
        "# Trial\nUse the label when it contains at least two characters."
    )
    source = root / "choice.py"
    source.write_text(
        "def pick(data, fallback): return data['label'] if len(data['label']) > 2 else fallback"
    )
    draft = dict(
        document="spec.md",
        line=2,
        check=dict(
            kind="cases",
            source="choice.py",
            function="pick",
            samples=[
                dict(args=[{"label": "ok"}, "missing"], expected="ok"),
                dict(args=[{"label": ""}, "missing"], expected="missing"),
                dict(args=[{"label": "yes"}, "missing"], expected="yes"),
            ],
        ),
    )
    write(root / "testos-rule.json", draft)
    return source


def test_citation_to_repair_and_incremental_selection(link):
    source = rules(link)
    guide = link.inspect_project()["guide"]
    assert guide["contract"]["draft_present"]
    draft = submit(link)
    assert draft["status"] == "DRAFT", draft
    assert link.active() is None
    failure = approve(link)
    assert failure["gate"] == "BLOCK", failure
    assert "label" not in json.dumps([draft, guide, failure])
    local = repair_context.evidence(link)
    assert local["smallest_observed"]["actual"] == "missing"
    assert local["citation"]["line"] == 2
    original = source.read_text()
    source.write_text(original.replace("> ", ">= "))
    submit(link, "propose_retest")
    fixed = approve(link, "y\n")
    assert fixed["gate"] == "PASS", fixed
    source.write_text(original)
    item = link.analyze_changes()["regression_review"]["candidates"][0]
    assert item["reason"] == "changed_rule_target"
    submit(link, objective="regression", asset=item["asset"])
    assert approve(link, "y\n")["gate"] == "BLOCK"
    (link.project / "spec.md").write_text("Different requirement")
    assert link.analyze_changes()["regression_review"]["candidates"][0]["reason"] == "scope_changed"
    submit(link, "propose_retest")
    assert (
        CliRunner()
        .invoke(app, ["review-next", "--connection", str(link.root)], input="y\n")
        .exit_code
        != 0
    )
    assert repair_context.evidence(link, failure["receipt"])["smallest_observed"]["case"] == 1


def test_reject_edits_and_declined_approval(link):
    assert submit(link)["missing"] == ["public_rule_draft"]
    rules(link)
    submit(link)
    args = ["review-next", "--connection", str(link.root)]
    out = CliRunner().invoke(app, args, input="y\nn\n")
    assert out.exit_code != 0 and link.active() is None
    path = link.project / "testos-rule.json"
    body = json.loads(path.read_text())
    body["check"]["samples"][0]["expected"] = "missing"
    path.write_text(json.dumps(body))
    with pytest.raises(ValueError):
        agent_review.current_request(link)
    for doc in ["../other.md", "choice.py"]:
        path.write_text(json.dumps(dict(body, document=doc)))
        assert submit(link)["status"] == "NEEDS_INPUT"


@pytest.mark.parametrize(
    "sample,gate",
    [
        (dict(args=[["a", "b"], False], expected="b"), "PASS"),
        (dict(args=[[], False], expected=None), "INCONCLUSIVE"),
        (dict(args=[[1], True], expected=False), "BLOCK"),
    ],
)
def test_structured_outcomes(link, sample, gate):
    (link.project / "code.py").write_text("def last(items, flag): return flag or items[-1]")
    (link.project / "spec.txt").write_text("Check the specified final result")
    write(
        link.project / "testos-rule.json",
        dict(
            document="spec.txt",
            line=1,
            check=dict(kind="cases", source="code.py", function="last", samples=[sample]),
        ),
    )
    assert submit(link)["status"] == "DRAFT"
    assert approve(link)["gate"] == gate


def test_get_and_database_check(link, monkeypatch):
    totals = [1, 2, 2]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/total"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(dict(total=totals.pop(0))).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            root = link.project
            (root / "spec.md").write_text("The displayed count must equal the two saved records.")
            write(
                root / "testos-rule.json",
                dict(
                    document="spec.md",
                    line=1,
                    check=dict(kind="count", path="/total", field="total"),
                ),
            )
            assert submit(link)["missing"] == ["loopback_origin"]
            write(
                link.root / "target.json",
                dict(connection=link.pin, origin=f"http://127.0.0.1:{http.server_port}"),
            )
            schema = dict(
                type="object", required=["total"], properties=dict(total=dict(type="integer"))
            )
            write(
                root / "openapi.json",
                dict(
                    openapi="3.0.0",
                    paths={
                        "/total": dict(
                            get=dict(
                                responses={
                                    "200": dict(content={"application/json": dict(schema=schema)})
                                }
                            )
                        )
                    },
                ),
            )
            assert submit(link)["status"] == "NEEDS_INPUT"
            observer_plugins.manage(root, "install", "mongodb_observer")
            profile = link.root / "profile.json"
            write(
                profile,
                dict(
                    mode="mongodb",
                    port=27017,
                    database="demo",
                    collection="sample",
                    expected_count=2,
                ),
            )
            assert (
                CliRunner()
                .invoke(
                    app,
                    ["setup-monitor", str(profile), "--connection", str(link.root)],
                    input="y\n",
                )
                .exit_code
                == 0
            )
            answers = [1, 2, None]

            def fake(cfg):
                count = answers.pop(0)
                if count is None:
                    raise ValueError
                return dict(count=count, capped=False), [] if count == 2 else ["count"]

            monkeypatch.setattr(monitors, "mongodb", fake)
            assert submit(link)["status"] == "DRAFT"
            assert totals == [1, 2, 2]
            result = approve(link)
            assert result["gate"] == "BLOCK"
            assert result["diagnostic"]["failure_positions"] == ["api_count", "database_count"]
            for gate in ["PASS", "INCONCLUSIVE"]:
                submit(link, "propose_retest")
                assert approve(link, "y\n")["gate"] == gate
            # Even a successful contract check needs an actual value before comparison.
            monkeypatch.setattr(
                "testos_cli.local_api.check", lambda *a, **kw: dict(gate="PASS", steps=[])
            )
            submit(link, "propose_retest")
            assert approve(link, "y\n")["gate"] == "INCONCLUSIVE"
        finally:
            http.shutdown()
            thread.join()


def test_ci_needs_exact_fresh_approval(link):
    source = rules(link)
    cli = CliRunner()
    args = ["ci-check", "--connection", str(link.root)]

    def run(pin):
        return cli.invoke(app, [*args, "--plan-pin", pin])

    assert json.loads(cli.invoke(app, args).output)["execution"] == "NOT_RUN"
    assert run("0" * 64).exit_code == 2
    submit(link)
    approve_args = ["review-next", "--connection", str(link.root)]
    assert cli.invoke(app, approve_args, input="y\ny\ny\n").exit_code == 0
    assert run("0" * 64).exit_code == 2
    pin = link.inspect()["plan"]
    failure = run(pin)
    assert failure.exit_code == 1, failure.output
    assert json.loads(failure.output)["result"]["gate"] == "BLOCK"
    assert run(pin).exit_code == 2
    source.write_text(source.read_text().replace("> ", ">= "))
    submit(link, "propose_retest")
    assert cli.invoke(app, approve_args, input="y\n").exit_code == 0
    result = run(link.inspect()["plan"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["result"]["gate"] == "PASS"
    assert run(link.inspect()["plan"]).exit_code == 2


def test_plugin_preview(link):
    name = "mongodb_observer"
    cli = CliRunner()
    args = ["plugins", "install", name, "--connection", str(link.root)]

    def preview(*options):
        return cli.invoke(app, [*args, "--preview", *options])

    outcome = preview()
    assert outcome.exit_code == 0, outcome.output
    data = json.loads(outcome.output)
    assert data["after"]["state"] == "active" and data["before"]["state"] == "removed"
    assert data["manifest"]["protocol"] == "observer/1"
    assert preview("--version", "2").exit_code == 2
    path = observer_plugins.location(link.project, name)
    assert not path.exists()
    assert cli.invoke(app, args).exit_code == 0
    saved = path.read_bytes()
    observer_plugins.manage(link.project, "disable", name, preview=True)
    assert path.read_bytes() == saved


def test_ci_junit(link):
    import xml.etree.ElementTree as xml

    source = rules(link)
    cli = CliRunner()
    argv = ["ci-check", "--connection", str(link.root), "--junit"]

    def check(args, code):
        result = cli.invoke(app, args)
        assert result.exit_code == code, result.output
        root = xml.fromstring(result.output)
        assert root.get("failures") == str(int(code == 1))
        assert root.get("errors") == str(int(code == 2))
        assert (root.find("testcase/system-out") is None) == (code == 2)
        assert "spec.md" not in result.output and str(source) not in result.output

    check(argv, 2)
    for i in (1, 0):
        if i:
            submit(link)
        else:
            source.write_text(source.read_text().replace("> ", ">= "))
            submit(link, "propose_retest")
        assert (
            cli.invoke(
                app, ["review-next", "--connection", str(link.root)], input="y\ny\ny\n"
            ).exit_code
            == 0
        )
        args = [*argv, "--plan-pin", link.inspect()["plan"]]
        check(args, i)
        check(args, 2)
