import json
import socketserver
import threading
from contextlib import contextmanager

import pytest
from testos_cli import (
    agent_plan,
    agent_proposal,
    agent_review,
    connection,
    monitors,
    observer_plugins,
)
from testos_cli.guided import Reads
from testos_cli.local_retest import write
from testos_cli.main import app
from typer.testing import CliRunner
from wsproto import ConnectionType, WSConnection, events


@contextmanager
def feed():
    messages = []

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(2)
            protocol = WSConnection(ConnectionType.SERVER)
            protocol.receive_data(self.request.recv(8192))
            request = next(protocol.events())
            assert request.target == "/events"
            body = messages.pop(0)
            if body is None:
                return
            payload = protocol.send(events.AcceptConnection())
            for chunk in body if isinstance(body, list) else [body]:
                payload += protocol.send(events.TextMessage(data=chunk[:3], message_finished=False))
                payload += protocol.send(events.TextMessage(data=chunk[3:]))
            self.request.sendall(payload)

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1], messages
        finally:
            server.shutdown()
            thread.join(2)


def test_exit_and_memory_evidence():
    profile = monitors.ContainerProfile(
        mode="docker",
        container="a" * 64,
        running=False,
        max_restarts=0,
        oom_killed=False,
        exit_code=0,
    )
    state = dict(Running=False, Status="exited", OOMKilled=True, ExitCode=137)
    data = dict(Id="a" * 64, State=state, RestartCount=1)
    assert monitors.container_state(profile, data)[1] == ["restarts", "oom_killed", "exit_code"]
    state.update(ExitCode=0, OOMKilled=False)
    data.update(RestartCount=0)
    assert monitors.container_state(profile, data)[1] == []
    state.update(ExitCode=False)
    with pytest.raises(ValueError):
        monitors.container_state(profile, data)


def test_reconnect_and_order():
    with feed() as (port, queue):
        cfg = monitors.SocketProfile(
            mode="websocket",
            port=port,
            path="/events",
            fields={"n": "integer"},
            connections=2,
            messages_per_connection=2,
            sequence_field="n",
        )
        for number, failure in [(3, []), (2, ["event_3:sequence"]), (5, ["event_3:sequence"])]:
            queue.extend(
                [['{"n":1}', '{"n":2}'], [json.dumps({"n": i}) for i in (number, number + 1)]]
            )
            facts, errors = monitors.websocket(cfg)
            assert errors == failure and facts["connections"] == 2 and facts["messages"] == 4
        queue.extend([['{"n":1}', '{"n":2}'], None])
        with pytest.raises(ValueError):
            monitors.websocket(cfg)


def test_websocket_agent_and_recheck(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    (project / "requirements.txt").write_text("wsproto")
    connection.start(tmp_path / "connection", project)
    link = connection.operator(tmp_path / "connection")
    assert link.propose_test_plan("websocket")["status"] == "NEEDS_INPUT"
    assert any(x["objective"] == "websocket" for x in link.inspect_project()["recommended_checks"])
    with feed() as (port, messages):
        messages.extend(['{"size":-1,"private":"local-only"}', '{"size":1}', None])
        observer_plugins.manage(project, "install", "websocket_observer")
        path = tmp_path / "monitor.json"
        write(
            path,
            dict(
                mode="websocket",
                port=port,
                path="/events",
                fields={"size": "integer"},
                bounds={"size": dict(minimum=0)},
            ),
        )
        cli = CliRunner()
        out = cli.invoke(
            app, ["setup-monitor", str(path), "--connection", str(link.root)], input="y\n"
        )
        assert out.exit_code == 0, out.output
        for i, gate in enumerate(("BLOCK", "PASS", "INCONCLUSIVE")):
            tool = "propose_test_plan" if not i else "propose_retest"
            args = {"objective": "websocket"} if not i else {}
            reader = Reads(
                link.root,
                {tool: getattr(link, tool)},
                schemas={"propose_test_plan": agent_proposal.PROPOSAL},
            )
            reply = reader.read(tool, args)
            agent_review.remember(link, tool, args, reply, reader.last_audit)
            assert "/events" not in json.dumps(reply)
            review = cli.invoke(
                app, ["review-next", "--connection", str(link.root)], input="y\ny\n"
            )
            assert review.exit_code == 0, (review.output, review.exception)
            assert len(messages) == 3 - i
            assert link.inspect()["state"] == "AVAILABLE"
            report = link.run()
            assert report["gate"] == gate, report
            if not i:
                assert report["stages"][0]["failed_limits"] == ["minimum:1"]
            assert "local-only" not in json.dumps(report)
            assert "local-only" not in (link.active().folder / "websocket.json").read_text()
        observer_plugins.manage(project, "disable", "websocket_observer")
        assert link.propose_test_plan("websocket")["status"] == "NEEDS_INPUT"
        assert link.result()["gate"] == "INCONCLUSIVE"


@pytest.mark.parametrize(
    "spec",
    [
        dict(mode="mongodb", database="admin", collection="c", port=27017, expected_count=0),
        dict(
            mode="mongodb",
            database="a",
            collection="b",
            port=27017,
            expected_count=0,
            query="anything",
        ),
        dict(mode="docker", container="short", running=True, max_restarts=0),
        dict(mode="docker", container="a" * 64, running=True, max_restarts=0, host="other"),
        dict(mode="websocket", port=3000, path="/test", fields={"secret": "integer"}),
        dict(mode="websocket", port=3000, path="/test", fields={"k": "integer"}, payload="write"),
    ],
)
def test_cannot_expand_monitor_scope(spec):
    with pytest.raises(ValueError):
        monitors.PROFILE.validate_python(spec)


@pytest.mark.parametrize("mode", ["websocket", "docker", "mongodb"])
def test_no_mixed_approval(mode):
    with pytest.raises(ValueError):
        agent_plan.Plan(format="agent-plan/8", monitor=mode, project=True).order()
    with pytest.raises(ValueError):
        agent_plan.Plan(format="agent-plan/1", monitor=mode).order()
