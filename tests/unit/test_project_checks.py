"""Verified per-item memory, real disposable rollback, local exchange and route constraints."""

import json

import pytest
from test_agent_review import review, suggest
from test_check_pack import BAD, GOOD, MANIFEST, choice, invoke
from test_check_pack import link as link
from testos_cli import agent_relay, check_pack, connection, pack_author, trace_check
from testos_cli.local_retest import read


def run(link):
    args = choice(link)
    assert suggest(link, **args)["status"] == "DRAFT"
    review(link, ["y", "y"])
    return agent_relay.advance(link, True)


def test_per_check_memory(link):
    observations = check_pack.file(link.project, 1)
    failure = run(link)
    for expected, data in [("PASS", GOOD), ("BLOCK", BAD), ("PASS", GOOD)]:
        observations.write_text(json.dumps(data))
        assert run(link)["gate"] == expected
    reopened = connection.operator(link.root)
    info = reopened.inspect_project()
    memory = info["guide"]["pack"]["checks"][0]["memory"]
    assert memory["counts"] == dict(PASS=2, BLOCK=2, INCONCLUSIVE=0)
    assert memory["recurrences"] == 1 and memory["last_failure"] != failure["receipt"]
    assert info["focus"]["prior_failures"] == [1]
    assert "movements" not in json.dumps(info["focus"])
    manifest = read(link.project / check_pack.NAME)
    manifest["checks"][0]["reference"]["records"][0]["movements"] = [-10, -10, 10]
    (link.project / check_pack.NAME).write_text(json.dumps(manifest))
    assert not reopened.inspect_project()["focus"]["prior_failures"]


@pytest.mark.parametrize("language", ["py", "ts"])
def test_reachable_imports(link, language):
    root = link.project
    doc = json.loads(json.dumps(MANIFEST))
    doc["checks"][1]["sources"] = ["entry." + language]
    (root / check_pack.NAME).write_text(json.dumps(doc))
    files = {
        "py": ["import middle", "import leaf", "n=1"],
        "ts": ["import './middle';", "import './leaf';", "let n=1;"],
    }[language]
    for name, src in zip(["entry", "middle", "leaf"], files, strict=True):
        (root / (name + "." + language)).write_text(src)
    revision = pack_author.inspect(root)["checks"][1]["revision"]
    assert revision
    check_pack.file(root, 2).write_text(
        json.dumps(dict(revision=revision, data=MANIFEST["checks"][1]["reference"]))
    )
    check_pack.file(root, 1).write_text(json.dumps(GOOD))
    assert run(link)["gate"] == "PASS"
    (root / ("other." + language)).write_text("n=8")
    assert choice(link)["operations"] == [1]
    (root / ("leaf." + language)).write_text("n=9")
    info = link.inspect_project()
    assert info["focus"]["impacted"] == info["focus"]["refresh"] == [2]
    assert info["guide"]["pack"]["checks"][1]["dependency_count"] == 3
    assert info["focus"]["action"] == "refresh_observations"
    assert choice(link)["operations"] == [1, 2]
    assert link.propose_test_plan(**choice(link))["status"] == "NEEDS_INPUT"
    assert "leaf." not in json.dumps(info["focus"])


@pytest.mark.parametrize("kind", ["recovery", "transfer", "route"])
def test_approved_single_trace(link, kind):
    from test_agent_progress import plan
    from testos_cli.local_retest import write

    if kind == "route":
        pytest.importorskip("mujoco")
    rule, bad = pack_author.example(kind + "_trace")
    root = link.project
    write(root / "testos.json", plan(kind, rule["limit"]))
    write(root / "reference.json", rule["reference"])
    write(root / "trace.json", bad)
    assert suggest(link, objective="trace")["status"] == "DRAFT"
    review(link, ["y", "y"])
    failure = agent_relay.advance(link, True)
    assert failure["gate"] == "BLOCK"
    if kind == "transfer":
        bad["entries"][1]["op"] = 7
        good = bad
    elif kind == "recovery":
        good = dict(atomic=True, retry=True, deduplicate=True)
    else:
        from test_agent_progress import GOOD as control

        good = control
    (root / "trace.json").write_text(json.dumps(good))
    suggest(link, tool="propose_retest")
    review(link, ["y"])
    passed = agent_relay.advance(link, True)
    assert passed["gate"] == "PASS" and passed["parent"] == failure["receipt"]


def test_multi_transfer_and_bounds():
    rule, observation = pack_author.example("transfer_trace")
    ref = rule["reference"]
    ref["transfers"].append(dict(op=8, debit=2, credit=1, amount=4))
    observation["after"] = observation["before"]
    observation["entries"].extend([dict(op=7, key=2, change=-4), dict(op=8, key=1, change=4)])
    result, facts = evaluate("transfer", ref, observation)
    assert result == "BLOCK" and facts["conserved"] and facts["first_affected"] == [1, 2]
    observation["entries"][1]["op"] = 7
    observation["entries"][2]["op"] = 8
    assert evaluate("transfer", ref, observation)[0] == "PASS"
    scenario, _ = pack_author.example("recovery_trace")
    config = dict(atomic=True, retry=True, deduplicate=True)
    cuts = [dict(point=c["point"], transaction=2) for c in scenario["reference"]["cuts"]]
    assert evaluate("recovery", dict(ref, cuts=cuts), config)[0] == "PASS"
    # Missing, duplicated and out-of-range cuts cannot silently reduce coverage.
    for invalid in [[], [cuts[0], cuts[0]], [dict(cuts[0], transaction=3)]]:
        assert evaluate("recovery", dict(ref, cuts=invalid), config)[0] == "INCONCLUSIVE"


def test_conservative():
    src = check_pack.Check(
        method="queue_trace", limit=0, reference={"submitted": ["a"]}, sources=["a.py"]
    )
    files = {"a.py": b"__import__(name)", "b.py": b"a=1"}
    assert check_pack.dependencies_for(src, files) == (["a.py", "b.py"], True)


def evaluate(name, ref, data):
    scope = trace_check.Limits(
        format="trace-check/1",
        kind=name,
        reference="ref.json",
        candidate="example.json",
        limit=2 if name == "route" else 0,
    )
    facts = trace_check.observe(scope, ref, data)
    return trace_check.verdict(scope, facts), facts


def test_cross_account():
    rule, data = pack_author.example("transfer_trace")
    ref = rule["reference"]
    gate, facts = evaluate("transfer", ref, data)
    assert gate == "BLOCK" and facts["conserved"] and not facts["after_mismatches"]
    assert facts["missing_legs"] == facts["extra_legs"] == 1
    assert facts["first_affected"] == [1]
    data["entries"][1]["op"] = 7
    assert evaluate("transfer", ref, data)[0] == "PASS"
    data["after"].append(data["after"][0])
    assert evaluate("transfer", ref, data)[0] == "BLOCK"
    assert evaluate("transfer", ref, dict(data, closed=False))[0] == "INCONCLUSIVE"


@pytest.mark.parametrize("workers", [1, 4])
def test_fault_plan(link, tmp_path, monkeypatch, workers):
    from testos_cli import recovery_check

    calls = []
    original = recovery_check.trial

    def count(path, *args):
        calls.append(path)
        return original(path, *args)

    monkeypatch.setattr(recovery_check, "trial", count)
    rule, data = pack_author.example("recovery_trace")
    if workers > 1:
        rule["reference"]["retry_workers"] = workers
    (link.project / check_pack.NAME).write_text(
        json.dumps(dict(format="testos-checks/1", checks=[rule]))
    )
    trace = check_pack.file(link.project, 1)
    trace.write_text(json.dumps(data))
    assert pack_author.inspect(link.project)["required_ready"]
    suggest(link, **choice(link))
    review(link, ["y", "y"])
    assert not calls
    failed = agent_relay.advance(link, True)
    assert failed["gate"] == "BLOCK"
    rows = link.result()["pack"][0]["facts"]["trials"]
    assert [r["checkpoint"] for r in rows] == [False, False, True]
    assert rows[2]["final"]["extra_legs"] == 2 * workers
    detail = connection.trace_findings(link.result()["pack"][0]["facts"])
    assert detail["checkpoints"] == [1, 2] and 3 in detail["extra"]
    if workers > 1:
        assert all(
            r["replay"]["completed"] == workers and r["replay"]["overlap_ns"] > 0 for r in rows
        )
    assert len(calls) == 3 and all(not p.parent.exists() for p in calls)
    trace.write_text(json.dumps(dict(data, atomic=True, deduplicate=True)))
    suggest(link, tool="propose_retest")
    review(link, ["y"])
    passed = agent_relay.advance(link, True)
    assert passed["parent"] == failed["receipt"] and passed["gate"] == "PASS"
    assert len(calls) == 6 and all(not p.parent.exists() for p in calls)
    if workers > 1:
        facts = link.result()["pack"][0]["facts"]
        rules = trace_check.evidence_requirements("recovery", rule["reference"])
        assert recovery_check.verdict(facts, rules) == "PASS"
        for bad in (dict(overlap_ns=0), dict(workers=2, completed=2), dict(completed=workers - 1)):
            batch = facts["trials"][0]["replay"]
            facts["trials"][0]["replay"] = dict(batch, **bad)
            assert recovery_check.verdict(facts, rules) == "INCONCLUSIVE"
            facts["trials"][0]["replay"] = batch
        del facts["trials"][0]["replay"]
        assert recovery_check.verdict(facts, rules) == "INCONCLUSIVE"
    assert evaluate(
        "recovery", rule["reference"], dict(data, atomic=True, deduplicate=True, retry=False)
    )[0] == ("BLOCK" if workers == 1 else "INCONCLUSIVE")


def test_local_market(link, tmp_path):
    opts = ["--connection", link.root]
    catalog = invoke("plugins", "search", "sqlite", "--kind", "template", *opts)
    starter = next(row for row in catalog if row["id"] == "recovery_trace")
    assert starter["scaffold"][-1] == starter["id"]
    src = tmp_path / "data"
    invoke("plugins", "scaffold", src, "--starter", starter["id"])
    package = tmp_path / "rules.json"
    dest = tmp_path / "imported"
    args = ["--bundle-file", package]
    exported = invoke("plugins", "bundle", src, *args)
    assert "atomic" not in package.read_text() and "observations" not in package.read_text()
    preview = invoke("plugins", "import", dest, *args)
    assert preview["status"] == "PREVIEW" and preview["digest"] == exported["digest"]
    assert not dest.exists()
    invoke("plugins", "import", dest, *args, "--digest", "0" * 64, expected=2)
    assert not dest.exists()
    assert (
        invoke("plugins", "import", dest, *args, "--digest", preview["digest"])["status"]
        == "IMPORTED"
    )
    assert not check_pack.file(dest, 1).exists()
    assert not pack_author.inspect(dest)["required_ready"]
    invoke("plugins", "import", dest, *args, "--digest", preview["digest"], expected=2)
    child = tmp_path / "bad"
    package.write_text(json.dumps(dict(read(package), command="bad")))
    invoke("plugins", "import", child, *args, expected=2)
    assert not child.exists()


def test_route():
    pytest.importorskip("mujoco")
    from test_agent_progress import GOOD as safe

    rule, unsafe = pack_author.example("route_trace")
    ref = rule["reference"]
    assert evaluate("route", ref, unsafe)[0] == "BLOCK"
    result, facts = evaluate("route", ref, safe)
    assert result == "PASS" and len(facts["checkpoint_ticks"]) == 1
    assert evaluate("route", dict(ref, mass_g=1800), safe)[0] == "BLOCK"
    speed = dict(ref, checkpoints=[dict(ref["checkpoints"][0], deadline=120)])
    assert evaluate("route", speed, safe)[0] == "BLOCK"
    moving = dict(ref, barriers=[dict(ref["barriers"][0], y_mm=800, end_y_mm=0)])
    result, facts = evaluate("route", moving, safe)
    assert result == "BLOCK" and facts["contacts"] > 0
    assert evaluate("route", ref, dict(forces=safe["forces"][:-1]))[0] == "INCONCLUSIVE"
