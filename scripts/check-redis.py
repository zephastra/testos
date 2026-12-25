"""Opt-in Redis 7 exercise on a fresh loopback container. No customer endpoints."""

import asyncio
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import redis
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner


@contextmanager
def server(image):
    runtime = "docker" if os.getenv("TESTOS_CHECK_DOCKER") == "1" else "podman"
    name = "testos-redis-" + uuid4().hex[:16]
    admin, reader = (secrets.token_hex(20) for _ in range(2))

    def command(*args):
        return subprocess.run(
            [runtime, *args],
            env={
                **os.environ,
                "ADMIN_HASH": hashlib.sha256(admin.encode()).hexdigest(),
                "READER_HASH": hashlib.sha256(reader.encode()).hexdigest(),
            },
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout.strip()

    bootstrap = (
        'echo "user default on #$ADMIN_HASH ~* &* +@all" >/tmp/users.acl; '
        'echo "user reader on #$READER_HASH ~testos:* -@all +lrange +getrange" >>/tmp/users.acl; '
        'exec redis-server --aclfile /tmp/users.acl --save "" --appendonly no'
    )
    command(
        "run",
        "--rm",
        "-d",
        "--pull=never",
        "--name",
        name,
        "-p",
        "127.0.0.1::6379",
        "-e",
        "ADMIN_HASH",
        "-e",
        "READER_HASH",
        image,
        "sh",
        "-ec",
        bootstrap,
    )
    try:
        port = int(command("port", name, "6379").split(":")[-1])
        db = redis.Redis(host="127.0.0.1", port=port, password=admin, socket_timeout=2)
        for _ in range(35):
            try:
                if db.ping():
                    break
            except redis.RedisError:
                time.sleep(0.2)
        else:
            raise RuntimeError("Cannot start disposable Redis")
        with db:
            yield db, port, reader
    finally:
        command("stop", "--time", "3", name)


async def exercise(base, db, port, reader):
    project = base / "project"
    project.mkdir()
    link = base / "review"
    (project / "package.json").write_text('{"scripts":{"test":"never-execute"}}')
    (project / "sample.ts").write_text("export const answer = 42;")
    credential = base / "secret"
    credential.write_text(reader, encoding="utf8")

    def cli(*args, inputs=None):
        res = CliRunner().invoke(app, [*map(str, args), "--connection", str(link)], input=inputs)
        if res.exit_code:
            raise RuntimeError(f"{args[0]} failed: {type(res.exception).__name__}")

    cli("setup", "--project", project)
    profiles = [
        tomllib.loads((link / "codex.toml").read_text(encoding="utf8"))["mcp_servers"]["testos"],
        read(link / "workbuddy.json")["mcpServers"]["testos"],
        read(link / "openclaw.json")["mcp"]["servers"]["testos"],
    ]
    key = "testos:private_batch"
    ids = ["item_one", "item_two"]
    closed = json.dumps({"closed": True})

    def event(i, ms=8, ok=True):
        return json.dumps(dict(id=ids[i], elapsed_ms=ms, success=ok))

    def configure(mode):
        path = base / (mode + ".json")
        extra = (
            dict(submitted=ids, limit_ms=100)
            if mode == "queue"
            else dict(initial="initial_marker", expected="expected_marker")
        )
        write(
            path,
            dict(
                mode=mode,
                port=port,
                user="reader",
                password_file=str(credential),
                key=key,
                deadline_ms=1800,
                **extra,
            ),
        )
        cli("setup-redis", path, inputs="y\n")

    async def request(client, tool, **kwargs):
        res = await client.call_tool(tool, kwargs)
        assert not res.isError, tool
        body = res.content[0].text
        assert all(
            item not in body
            for item in (reader, key, *ids, "expected_marker", str(base), "never-execute")
        )
        return json.loads(body)

    def reads(method):
        return db.info("commandstats").get("cmdstat_" + method, {}).get("calls", 0)

    async def run(client, mode, produce):
        metric = "lrange" if mode == "queue" else "getrange"
        before = reads(metric)
        await request(client, "inspect_test")

        async def writer():
            for _ in range(250):
                if reads(metric) > before:
                    produce()
                    return
                await asyncio.sleep(0.02)
            raise RuntimeError("Observer did not start")

        result, _ = await asyncio.gather(request(client, "run_test"), writer())
        after = reads(metric)
        assert 1 < after - before <= 50
        assert (await request(client, "test_result"))["receipt"] == result["receipt"]
        assert reads(metric) == after
        return result

    async def cases(client, i):
        mode = "eventual" if i == 2 else "queue"
        if i == 0:
            missing = await request(client, "propose_test_plan", objective=mode)
            assert missing["status"] == "NEEDS_INPUT"
            configure(mode)
        if i == 2:
            configure(mode)
        catalog = await request(client, "list_capabilities")
        assert any(x["configured"] and x["objective"] == mode for x in catalog["capabilities"])
        if i == 1:
            retry = await request(client, "propose_retest")
            assert retry["original"] == failure
            cli("review-next", inputs="y\n")
        else:
            proposal = await request(client, "propose_test_plan", objective=mode)
            assert proposal["status"] == "DRAFT"
            cli("review-next", inputs="y\ny\n")
        if i == 2:
            db.set(key, "initial_marker")

            def producer():
                db.set(key, "expected_marker")
        else:

            def producer():
                db.rpush(key, event(0), event(0, 120, False) if i == 0 else event(1), closed)

        outcome = await run(client, mode, producer)
        assert outcome["gate"] == ("BLOCK" if i == 0 else "PASS")
        stage = outcome["stages"][0]
        if not i:
            info = stage["observations"]
            assert all(info[k] == 1 for k in ("duplicates", "late", "failed", "missing"))
            assert info["missing_positions"] == [2] and info["duplicate_positions"] == [1]
        if i == 1:
            memory = (await request(client, "inspect_project"))["history"]
            assert memory["regressions"][-1]["failure"] == failure
            pattern = memory["failure_patterns"][0]
            assert pattern["latest_verified_retest"] == outcome["receipt"]
            assert set(pattern["location"]["delivery_failures"]) == {
                "duplicates",
                "late",
                "failed",
                "missing",
            }
        print(
            json.dumps(
                dict(
                    profile=i + 1,
                    mode=mode,
                    gate=stage["gate"],
                    facts=stage["observations"],
                    samples=stage["samples"],
                    replayed_without_read=True,
                )
            ),
            flush=True,
        )
        assert db.delete(key) == 1
        return outcome["receipt"]

    failure = None
    for i, profile in enumerate(profiles):
        config = StdioServerParameters(
            **profile, env={"TESTOS_PROJECT_HOME": os.environ["TESTOS_PROJECT_HOME"]}
        )
        async with stdio_client(config) as pipes, ClientSession(*pipes) as client:
            await client.initialize()
            sha = await cases(client, i)
            if i == 0:
                failure = sha
    assert db.dbsize() == 0
    print("Recovered. 3 stdio profiles. No external AI.")


if __name__ == "__main__":
    with server(sys.argv[1]) as server_info, tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        with patch.dict(os.environ, TESTOS_PROJECT_HOME=str(root / "history")):
            asyncio.run(exercise(root, *server_info))
