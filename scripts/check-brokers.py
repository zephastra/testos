"""Opt-in test on new, disposable loopback brokers. Does not use a configured service."""

import base64
import json
import os
import secrets
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from testos_cli import agent_proposal, brokers, connection
from testos_cli.local_retest import write


@contextmanager
def server(image, port, **environment):
    name = "testos-" + uuid4().hex
    runtime = os.getenv("TESTOS_CONTAINER", "podman")

    def command(*args, stdin=None):
        result = subprocess.run(
            [runtime, *args],
            capture_output=True,
            text=True,
            input=stdin,
            env={**os.environ, **environment},
            timeout=90,
        )
        if result.returncode:
            raise RuntimeError(f"{args[0]} failed with status {result.returncode}")
        return result.stdout.strip()

    command(
        "run",
        "--rm",
        "-d",
        "--pull=never",
        "--name",
        name,
        "-p",
        f"127.0.0.1::{port}",
        *(p for k in environment for p in ("-e", k)),
        image,
    )
    try:
        addr = command("port", name, str(port) + "/tcp")
        assert addr.startswith("127.0.0.1:")

        def run(*args, stdin=None):
            return command("exec", "-i", name, *args, stdin=stdin)

        yield int(addr.split(":")[-1]), run
    finally:
        command("rm", "-f", name)


def wait(fn):
    for _ in range(60):
        try:
            return fn()
        except (AssertionError, OSError, RuntimeError, ValueError, KeyError):
            time.sleep(1)
    raise RuntimeError("Broker did not become ready")


def verify(root, cfg, gate):
    app = root / "app"
    app.mkdir(exist_ok=True)
    from testos_cli.observer_plugins import manage

    manage(app, "install", cfg.mode + "_observer", "1")
    path = brokers.location(app, cfg.mode)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(uuid4().hex + ".tmp")
    write(tmp, dict(project=str(app), config=cfg.model_dump()))
    tmp.replace(path)
    folder = root / uuid4().hex
    connection.start(folder, app)
    link = connection.operator(folder)
    reply, plan = agent_proposal.selection(link, cfg.mode)
    assert reply["status"] == "DRAFT", reply
    file = app / ("plan-" + uuid4().hex + ".json")
    write(file, plan)
    pin = connection.publish(link, file, False, None, False)["approval_digest"]
    connection.publish(link, file, False, pin, False)
    link.inspect()
    link.run()
    result = link.result()
    assert cfg.name not in json.dumps(result)
    assert result["gate"] == gate, result
    stage = result["stages"][0]
    print(json.dumps(dict(receipt=result["receipt"], **stage)), flush=True)
    return stage["observations"]


@contextmanager
def rabbit_server(root):
    secret = secrets.token_hex(24)
    with server(
        os.getenv("RABBIT_IMAGE", "rabbitmq:4-management-alpine"),
        15672,
        # Management counters must refresh several times inside the short fixture window.
        # This changes only the temporary broker, never an operator's server.
        RABBITMQ_SERVER_ADDITIONAL_ERL_ARGS="-rabbit collect_statistics_interval 500",
        RABBITMQ_DEFAULT_USER="fixture",
        RABBITMQ_DEFAULT_PASS=secret,
    ) as (port, run):

        def api(path, data=None, method="PUT"):
            req = Request(
                f"http://127.0.0.1:{port}/api/" + path,
                data=json.dumps(data).encode() if data else None,
                method=method,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Basic "
                    + base64.b64encode(("fixture:" + secret).encode()).decode(),
                },
            )
            with build_opener(ProxyHandler({})).open(req, timeout=3) as response:
                return json.loads(response.read() or b"{}")

        wait(lambda: api("overview", method="GET"))
        pwd = secrets.token_hex(24)
        file = root / "rabbit.pwd"
        file.write_text(pwd)
        api("users/observer", dict(password=pwd, tags="management"))
        api("permissions/%2F/observer", dict(configure="^$", write="^$", read="^$"))
        api("queues/%2F/job-test", dict(durable=True, auto_delete=False, arguments={}))

        def publish(payload):
            receipt = api(
                "exchanges/%2F/amq.default/publish",
                dict(
                    properties={},
                    routing_key="job-test",
                    payload=payload,
                    payload_encoding="string",
                ),
                "POST",
            )
            if not receipt.get("routed"):
                raise RuntimeError("Message not routed")

        cfg = brokers.Profile(
            mode="rabbitmq",
            port=port,
            name="job-test",
            user="observer",
            vhost="/",
            password_file=str(file),
            max_ready=0,
            max_unacked=0,
            min_consumers=0,
        )

        yield cfg, publish, api


def rabbit(root):
    with rabbit_server(root) as (cfg, publish, api):
        publish("synthetic")

        def available():
            assert brokers.rabbitmq(root / "app", cfg)["ready"] == 1

        wait(available)
        assert verify(root, cfg, "BLOCK")["ready"] == 1
        assert verify(root, cfg.model_copy(update={"max_ready": 1}), "PASS")["ready"] == 1
        verify(root, cfg.model_copy(update={"name": "absent-test-queue"}), "INCONCLUSIVE")
        assert api("queues/%2F/job-test", method="GET")["messages_ready"] == 1


@contextmanager
def kafka_server(root):
    with server(
        os.getenv("KAFKA_IMAGE", "apache/kafka:3.9.1"), 9092, KAFKA_HEAP_OPTS="-Xms128M -Xmx384M"
    ) as (port, run):

        def tool(tool, *args, stdin=None):
            return run(
                "/opt/kafka/bin/kafka-" + tool + ".sh",
                "--bootstrap-server",
                "localhost:9092",
                *args,
                stdin=stdin,
            )

        time.sleep(9)
        wait(
            lambda: tool(
                "topics",
                "--create",
                "--topic",
                "work-log",
                "--if-not-exists",
                "--partitions",
                "1",
                "--replication-factor",
                "1",
            )
        )

        def publish(payload):
            tool("console-producer", "--topic", "work-log", stdin=payload + "\n")

        cfg = brokers.Profile(
            mode="kafka", port=port, name="work-log", partition=0, min_end_offset=2
        )
        yield cfg, publish, tool


def kafka(root):
    with kafka_server(root) as (cfg, publish, tool):
        publish("a\nb")
        assert verify(root, cfg, "PASS")["end"] == 2
        group = ("--group", "check-group", "--topic", "work-log", "--reset-offsets", "--execute")
        tool("consumer-groups", *group, "--to-offset", "1")
        cfg = cfg.model_copy(update={"group": "check-group", "max_lag": 0})
        assert verify(root, cfg, "BLOCK")["lag"] == 1
        assert verify(root, cfg, "BLOCK")["lag"] == 1
        tool("consumer-groups", *group, "--to-latest")
        assert verify(root, cfg, "PASS")["lag"] == 0
        verify(root, cfg.model_copy(update={"partition": 99}), "INCONCLUSIVE")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        os.environ["TESTOS_PROJECT_HOME"] = str(root / "history")
        for key, check in (("rabbitmq", rabbit), ("kafka", kafka)):
            if os.getenv("BROKER", key) == key:
                check(root)
