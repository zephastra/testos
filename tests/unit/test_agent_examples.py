import json

import pytest
from testos_cli import agent_memory, agent_review, connection, repair_context
from testos_cli.agent_proposal import PROPOSAL
from testos_cli.guided import Reads
from testos_cli.main import app
from typer.testing import CliRunner


def propose(link, tool="propose_test_plan", **args):
    reader = Reads(link.root, {tool: getattr(link, tool)}, schemas={"propose_test_plan": PROPOSAL})
    reply = reader.read(tool, args)
    agent_review.remember(link, tool, args, reply, reader.last_audit)
    return reply


def review(link, answers):
    result = CliRunner().invoke(app, ["review-next", "--connection", str(link.root)], input=answers)
    assert result.exit_code == 0, (result.output, result.exception)
    assert link.run()["state"] == "INSPECT_FIRST"
    assert link.inspect()["state"] == "AVAILABLE"
    return link.run()


@pytest.mark.parametrize(
    "name,text",
    [
        ("filter.py", "def ready(n):\n    return n >= 20\n"),
        ("calc.ts", "export function ready(n:number):boolean { return n >= 20; }"),
        ("calc.js", "function ready(n) { return n >= 20; }"),
    ],
)
def test_no_tests_roundtrip(tmp_path, monkeypatch, name, text):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "history"))
    root = tmp_path / "app"
    root.mkdir()
    src = root / name
    src.write_text(text)
    connection.start(tmp_path / "link", root)
    link = connection.operator(tmp_path / "link")
    guide = link.inspect_project()["guide"]
    assert name not in json.dumps(guide)
    draft = propose(link, **guide["choices"][0]["arguments"])
    assert draft["selected"]["probes"] == 6
    assert not link.active()
    failed = review(link, "REQ-9\n[false,false,true,false,false,false]\ny\ny\n")
    assert failed["gate"] == "BLOCK"
    assert failed["diagnostic"]["failure_positions"][0]["case"] == 2
    assert name not in json.dumps(failed)
    detail = repair_context.evidence(link)
    assert detail["source"] == name
    assert detail["failures"] == [
        dict(case=2, input=[20], expected=False, actual=True, result="MISMATCH")
    ]
    src.write_text(text.replace(">=", ">"))
    propose(link, "propose_retest")
    assert review(link, "y\n")["gate"] == "PASS"
    memory, _ = agent_memory.review(link)
    assert memory["regressions"][0]["failure"] == failed["receipt"]
    use = link.inspect_project()["guide"]["choices"][0]["arguments"]
    assert use["objective"] == "reuse"
    propose(link, **use)
    src.write_text(text)
    assert review(link, "y\n")["gate"] == "BLOCK"
    assert len(repair_context.evidence(link)["related"]) == 2
    assert repair_context.evidence(link, failed["receipt"])["source"] == name


def test_ambiguous_or_changed(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    src = root / "core.py"
    src.write_text("def one(x): return x+1\ndef two(x): return x*2\n")
    connection.start(tmp_path / "link", root)
    link = connection.operator(tmp_path / "link")
    assert propose(link, objective="auto")["missing"] == ["select_target"]
    propose(link, objective="examples", target=2)
    src.write_text("def one(x): return x+1\ndef two(x): return x*3\n")
    with pytest.raises(ValueError):
        agent_review.current_request(link)
    assert not link.active()
