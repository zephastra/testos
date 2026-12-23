"""Exercise the real proposal, decision, browser, storage and recovery boundary."""

import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from check_fields import provider
from flaskr_agent import prepare
from testos_cli import browser_directed as agent
from testos_cli.browser_case import assisted_run, read_case, survey
from testos_cli.local_fixture import Fixture, create
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint
from testos_contracts.browser_case import BrowserRule

GOAL = (
    "Test that a fictional new record and a later revision of that same record "
    "are both visible and persist correctly. Use distinct fictional words."
)


def notes(root):
    root.mkdir()
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "records")
    seed = root / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript(
            "CREATE TABLE notes(ref INTEGER PRIMARY KEY,content TEXT);"
            "INSERT INTO notes VALUES (5,'Reference');"
        )
    source = Path(__file__).resolve().parents[2] / "testing/form_example/text.py"
    (root / "harness.py").write_text(
        source.read_text(encoding="utf8").replace('FAULT = "none"', 'FAULT = "silent"'),
        encoding="utf8",
    )
    key = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    rule = BrowserRule(
        source="brief",
        entry="/notes",
        role="writer",
        create="/add",
        edit="/change/{id}",
        sample=5,
        table="notes",
        key="ref",
        fields={"memo": "content"},
    )
    return root, key, "harness.py", rule


def observe(root, target):
    args = prepare(root) if target == "upstream" else notes(root)
    draft = survey(*args)
    assert not draft["writes"]
    result = survey(*args, draft["approve"])
    assert result["status"] == "READY", result["evidence"]["gaps"]
    write(root / "trial.json", dict(source=result["ref"], target=target, fixture=args[1]))
    print(target, "read-only survey", result["status"], flush=True)


def run(root, budget):
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "records")
    context = read(root / "trial.json")
    source = context["source"]
    item = read_case(root, source)
    model = provider()
    preview = agent.propose(root, source, GOAL, model)
    forms = agent.forms_for(item["evidence"])
    expected = dict(goal=GOAL, forms={op: agent.fields(f) for op, f in forms.items()})
    assert preview["send"] == expected
    for controls in expected["forms"].values():
        for c in controls:
            assert set(c) == {"type", "id", "minimum", "maximum", "required"}
            assert c["type"] in {"input", "textarea"} and c["id"] in {"f1", "f2"}
    request = agent._request
    budget.mkdir(exist_ok=True)

    def bounded(base, config, body, headers):
        first, second = body["messages"]
        data = json.loads(second["content"])
        if first["content"] == agent.PLAN:
            assert data == expected
        else:
            assert first["content"] == agent.ACT
            op = data["operation"]
            ids = [c["id"] for c in expected["forms"][op]]
            assert sorted(data["pending"] + data["verified"]) == ids
            assert data == agent.offer(forms[op], op, data["pending"], data["verified"])
            assert set(data) == {
                "controls",
                "pending",
                "verified",
                "operation",
                "available",
                "valid_for_submission",
                "previous",
            }
        i = 1 + len(list(budget.glob("attempt-*.json")))
        if i > 12:
            raise ValueError("Stop. Review model budget.")
        write(
            budget / f"attempt-{i}.json",
            dict(target=context["target"], observation=fingerprint(data)),
        )
        print(context["target"], "request", i, data.get("available", "plan"), flush=True)
        return request(base, config, body, headers)

    with patch.object(agent, "_request", bounded):
        suggestion = agent.propose(root, source, GOAL, model, preview["approve"])
        if suggestion["status"] != "DRAFT":
            raise ValueError(suggestion["category"])
        ref = suggestion["workflow"]
        review = assisted_run(root, ref, model)
        assert review["writes"] == ["create", "update"] and review["scope"]["source"] == source
        assert review["scope"]["fixture"]["id"] == context["fixture"]
        assert review["max_calls"] <= 6
        result = assisted_run(root, ref, model, review["approve"])
        write(root / "result.json", dict(ref=result["ref"], workflow=ref))
    verify(root)


def verify(root):
    os.environ["TESTOS_PROJECT_HOME"] = str(root / "records")
    context = read(root / "trial.json")
    result = read(root / "result.json")
    record = read_case(root, result["ref"])
    evidence = record["evidence"]
    assert agent.opened(root, result["workflow"]) == record["scope"]["assisted"]
    assert record["scope"]["source"] == context["source"]
    assert Fixture(root, context["fixture"]).matches()
    print(
        context["target"],
        record["status"],
        evidence["recovery"],
        evidence["gaps"],
        [(x["decision"], x.get("ids")) for x in evidence["decisions"]],
        [(s.get("status"), s.get("ui")) for s in evidence["steps"]],
        flush=True,
    )
    assert [s["operation"] for s in evidence["steps"]] == ["create", "update"]
    assert evidence["recovery"] == "RESTORED"
    checks = record["result"]["checks"]
    assert (
        checks["request_trace"]
        == checks["create.saved_text"]
        == checks["create.visible_result"]
        == "PASS"
    )
    expected = "PASS" if context["target"] == "upstream" else "BLOCK"
    assert (
        record["status"]
        == checks["update.saved_text"]
        == checks["update.visible_result"]
        == expected
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode, path, *rest = sys.argv[1:]
    work = Path(path).resolve()
    if mode == "survey" and rest in (["upstream"], ["silent"]):
        observe(work, rest[0])
    elif mode == "--live" and len(rest) == 1:
        run(work, Path(rest[0]).resolve())
    elif mode == "--recheck" and not rest:
        verify(work)
    else:
        raise SystemExit(
            "Use survey NEW_DIR upstream|silent, --live DIR BUDGET_DIR, or --recheck DIR"
        )
