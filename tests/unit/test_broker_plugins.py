import json
import struct

import pytest
from testos_cli import agent_plan, brokers, connection
from testos_cli import observer_plugins as plugins
from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner


@pytest.fixture
def bound(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "state"))
    root = tmp_path / "project"
    root.mkdir()
    connection.start(tmp_path / "link", root)
    link = connection.operator(tmp_path / "link")
    path = tmp_path / "config.json"
    write(
        path,
        dict(
            mode="kafka",
            name="private-deliveries",
            port=17392,
            partition=0,
            group="private-consumer",
            max_lag=0,
        ),
    )
    runner = CliRunner()
    result = runner.invoke(
        app, ["setup-broker", str(path), "--connection", str(link.root)], input="y\n"
    )
    assert result.exit_code == 0, result.output
    return link


def test_plugin_lifecycle_and_guard(bound, monkeypatch):
    link = bound
    root = link.project
    name = "kafka_observer"
    assert link.propose_test_plan("kafka")["status"] == "NEEDS_INPUT"
    runner = CliRunner()
    for action in ("install", "doctor", "list"):
        result = runner.invoke(app, ["plugins", action, name, "--connection", str(link.root)])
        assert result.exit_code == 0 and "active" in result.output, result.output
    assert plugins.status(root.parent / "other", name) == "removed"
    with pytest.raises(ValueError):
        plugins.manage(root, "install", name, "2")
    with pytest.raises(ValueError):
        plugins.manage(root, "install", "untrusted.module")
    reply, plan = brokers.proposal(root, "kafka")
    assert "private-" not in json.dumps(reply)
    path = root / "testos.json"
    write(path, plan)
    out = root.parent / "result"
    pin = agent_plan.perform(path, out, None, None, None)["digest"]
    plugins.manage(root, "disable", name)
    assert link.propose_test_plan("kafka")["status"] == "NEEDS_INPUT"
    with pytest.raises(ValueError):
        agent_plan.perform(path, out, pin, None, None)
    plugins.manage(root, "enable", name)
    monkeypatch.setattr(brokers, "kafka", lambda *_: dict(start=0, end=2, committed=1, lag=1))
    failed = agent_plan.perform(path, out, pin, None, None)
    assert failed["gate"] == "BLOCK"
    plugins.manage(root, "remove", name)
    assert plugins.status(root, name) == "removed"
    assert agent_plan.verified(out, failed["digest"])["format"] == "agent-plan/6"
    plugins.manage(root, "rollback", name)
    assert plugins.status(root, name) == "active"
    config = plugins.location(root, name)
    data = read(config)
    data["current"]["version"] = "9"
    config.write_text(json.dumps(data))
    assert plugins.status(root, name) == "incompatible"
    assert link.propose_test_plan("kafka")["status"] == "NEEDS_INPUT"
    with pytest.raises(ValueError):
        agent_plan.perform(path, root.parent / "other", None, out, failed["digest"])


def test_profile_and_plan_fail_closed(bound, monkeypatch):
    root = bound.project
    cfg = brokers.configured(root, "kafka")
    with pytest.raises(ValueError):
        brokers.Profile.model_validate(dict(cfg.model_dump(), max_ready=0))
    with pytest.raises(ValueError):
        brokers.Profile.model_validate(dict(cfg.model_dump(), address="localhost"))
    for old in range(1, 6):
        with pytest.raises(ValueError):
            agent_plan.Plan.model_validate(dict(format=f"agent-plan/{old}", broker="kafka")).order()
    with pytest.raises(ValueError):
        agent_plan.Plan.model_validate(
            dict(format="agent-plan/6", broker="kafka", project=True)
        ).order()
    plugins.manage(root, "install", "kafka_observer")
    pin = brokers.bind(root, "kafka")
    for response in (b"", struct.pack(">i", 2), b"bad reply"):
        monkeypatch.setattr(brokers, "exchange", lambda *_, r=response: r)
        assert brokers.run(root, "kafka", pin)["gate"] == "INCONCLUSIVE"
    plugins.location(root, "kafka_observer").write_text("{}")
    assert plugins.status(root, "kafka_observer") == "invalid"
    assert bound.propose_test_plan("kafka")["status"] == "NEEDS_INPUT"
