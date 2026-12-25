"""Self-contained checks for trusted dispatch and blinded asynchronous receipts."""

import json
from contextlib import contextmanager

import pytest
from testos_cli import (
    agent_memory,
    agent_plan,
    agent_proposal,
    async_method,
    connection,
    redis_reader,
)
from testos_cli import (
    async_observation as observation,
)
from testos_cli import (
    capability_catalog as catalog,
)
from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint
from testos_driver_sdk.capabilities import Capability, CapabilityRegistry


def test_registry_rejects_duplicates_wrong_versions_and_missing_dependencies(monkeypatch):
    entry = Capability("example", "observer", "1", None, lambda: object())
    with pytest.raises(ValueError):
        CapabilityRegistry(entry, entry)
    reg = CapabilityRegistry(
        entry, Capability("offline", "observer", "1", None, lambda: object(), "absent_testos_dep")
    )
    assert reg.resolve("example", "observer") is not reg.resolve("example", "observer")
    for args in (
        ("unknown", "method"),
        ("offline", "observer"),
        ("example", "method"),
        ("example", "observer", "2"),
    ):
        with pytest.raises(ValueError):
            reg.resolve(*args)


def test_inventory_uses_metadata_and_never_runs_the_project(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    project = tmp_path / "example"
    project.mkdir()
    (project / "private.ts").write_text("throw Error('private_context')")
    (project / "package.json").write_text('{"devDependencies":{"playwright":"1"}}')
    (project / "setup.py").write_text("raise Exception('private_context')")
    root = tmp_path / "link"
    connection.start(root, project)
    link = connection.operator(root)
    base = catalog.registry().entries()

    def forbidden():
        raise AssertionError("Metadata only")

    extra = Capability("probe", "observer", "1", None, forbidden)
    monkeypatch.setattr(catalog, "registry", lambda: CapabilityRegistry(*base, extra))
    assert "probe" in link.list_capabilities()["methods"]
    assert link.list_capabilities()["runtime_verified"] is False
    report = link.inspect_project()
    assert report["signals"]["languages"]["TypeScript"] == 1
    assert report["signals"]["module_types"] == ["Node.js", "Python"]
    assert any(x["objective"] == "discover" for x in report["recommended_checks"])
    assert "private" not in json.dumps(report)
    assert link.propose_test_plan("queue")["status"] == "NEEDS_INPUT"
    assert link.active() is None
    assert {"queue", "eventual", "sequence"} <= set(
        agent_proposal.PROPOSAL["properties"]["objective"]["enum"]
    )


def test_old_approval_shape_and_stage_isolation(tmp_path):
    check = dict(origin="http://127.0.0.1:17200", steps=[dict(path="/", fields={"id": "integer"})])
    plan = agent_plan.Plan.model_validate(dict(format="agent-plan/1", api=check))
    record, _ = agent_plan.prepare(tmp_path, plan, None)
    assert not {"flow", "sequence", "observation"} & record["spec"].keys()
    for i in (1, 2, 3, 4):
        with pytest.raises(ValueError):
            agent_plan.Plan.model_validate(
                dict(format=f"agent-plan/{i}", observation="queue", api=check)
            ).order()
    with pytest.raises(ValueError):
        agent_plan.Plan.model_validate(
            dict(format="agent-plan/4", observation="queue", key="testos:other")
        )


def profile(mode):
    return dict(
        mode=mode,
        port=17001,
        user="reader",
        key="testos:private_key",
        password_file="not-opened",
        deadline_ms=250,
        **(
            dict(submitted=["private_id"], limit_ms=25)
            if mode == "queue"
            else dict(initial="new", expected="ready")
        ),
    )


@pytest.mark.parametrize(
    "bad",
    [
        dict(user="default"),
        dict(key="*"),
        dict(port=0),
        dict(submitted=[]),
        dict(submitted=["a", "a"]),
        dict(limit_ms=None),
        dict(deadline_ms=60000),
        dict(host="remote"),
        dict(password="not_a_credential"),
    ],
)
def test_scope_limits(bad):
    with pytest.raises(ValueError):
        observation.Profile.model_validate({**profile("queue"), **bad})


def event(**values):
    return json.dumps({"id": "private_id", "success": True, "elapsed_ms": 25, **values}).encode()


END = b'{"closed":true}'


@pytest.mark.parametrize(
    ("samples", "gate"),
    [
        ([[], [event(), END]], "PASS"),
        ([[], [END]], "BLOCK"),
        ([[], [event(), event(), END]], "BLOCK"),
        ([[], [event(elapsed_ms=26), END]], "BLOCK"),
        ([[], [event(success=False), END]], "BLOCK"),
        ([[], [event(id="unapproved"), END]], "BLOCK"),
        ([[event(), END]], "INCONCLUSIVE"),
        ([[], [event()]], "INCONCLUSIVE"),
        ([[], [event()], []], "INCONCLUSIVE"),
        ([[], [END, event()]], "INCONCLUSIVE"),
        ([[], [b'{"closed":false,"closed":true}']], "INCONCLUSIVE"),
        ([b"ready"], "INCONCLUSIVE"),
        ([b"new", b"ready"], "PASS"),
        ([b"new", b"pending"], "INCONCLUSIVE"),
    ],
)
def test_observe_and_replay_without_access(tmp_path, monkeypatch, samples, gate):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    project = tmp_path / "source"
    project.mkdir()
    mode = "eventual" if isinstance(samples[0], bytes) else "queue"
    cfg = profile(mode)
    path = observation.location(project, mode)
    path.parent.mkdir(parents=True)
    write(path, dict(config=cfg, project=str(project)))
    calls = []

    @contextmanager
    def source(root, config):
        def take():
            calls.append(1)
            return samples[min(len(calls), len(samples)) - 1]

        yield take

    monkeypatch.setattr(redis_reader, "connect", source)
    proposal, plan = observation.proposal(project, mode)
    assert "private" not in json.dumps(proposal)
    target = project / "testos.json"
    write(target, plan)
    folder = tmp_path / "run"
    approval = agent_plan.perform(target, folder, None, None, None)["digest"]
    assert not calls
    result = agent_plan.perform(target, folder, approval, None, None)
    assert result["gate"] == gate
    assert 1 <= len(calls) <= 50
    count = len(calls)
    evidence = folder / (mode + ".json")
    assert "private" not in evidence.read_text()
    verified = agent_plan.verified(folder, result["digest"])
    assert len(calls) == count and fingerprint(verified) == approval
    path.write_text(json.dumps(dict(project=str(project), config=dict(cfg, port=17002))))
    with pytest.raises(ValueError):
        agent_plan.perform(target, tmp_path / "other", approval, None, None)
    assert len(calls) == count
    evidence.write_text(json.dumps(dict(read(evidence), samples=1000)))
    with pytest.raises(ValueError):
        agent_plan.verified(folder, result["digest"])


def test_clock_timeout_is_never_success(monkeypatch):
    now = [0]
    monkeypatch.setattr(async_method, "monotonic_ns", lambda: now[0])

    def read_late():
        now[0] = 600_000_000
        return b"late"

    report = async_method.poll(read_late, lambda *_: dict(complete=True), 500)
    assert report["reason"] == "deadline" and report["observations"] == {}


def test_memory_counts_only_linked_fixes_with_same_location():
    def failed(receipt, rules="rules"):
        return dict(gate="BLOCK", receipt=receipt, rules=rules, location={"step": 1})

    index = agent_memory.failure_patterns(
        [failed("a"), dict(gate="PASS"), failed("b"), failed("c", "changed")],
        [dict(failure="a", verified_retest="fixed")],
    )
    assert len(index) == 2 and index[0]["occurrences"] == 2 and index[0]["linked_passes"] == 1
    assert index[0]["latest_verified_retest"] is None
