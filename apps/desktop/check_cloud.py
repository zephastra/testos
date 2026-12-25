"""Exercise desktop operations against disposable PostgreSQL and HTTP on loopback."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn


def port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def verify() -> None:
    from cloud import cloud
    from testos_cli.model_lab import fixture
    from testos_storage import bootstrap_owner

    pw = secrets.token_urlsafe(32)
    email = "trial@example.com"
    bootstrap_owner(email, "Trial", pw)
    service = uvicorn.Server(
        uvicorn.Config("testos_api.main:app", host="127.0.0.1", port=port(), log_level="error")
    )
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if service.started:
                break
            time.sleep(0.1)
        assert service.started
        token = ""

        def send(action: str, body: Any = None, **extra: Any) -> Any:
            return cloud(
                dict(
                    api="http://127.0.0.1:" + str(service.config.port),
                    session=token,
                    action=action,
                    body=body,
                    **extra,
                )
            )

        token = send("login", dict(email=email, password=pw, tenant_id="default"))["access_token"]
        assert send("me")["tenant_id"] == "default"
        req = dict(
            id="sample",
            title="Test",
            description="test",
            criteria=[dict(id="c", description="Test")],
            source_ref="spec",
            source_version="1",
        )
        assert send("publish", req, base=0)["version"] == 1
        assert send("requirements")[0]["content"]["title"] == "Test"
        try:
            send("publish", req, base=0)
        except ValueError as e:
            assert "409" in str(e)
        else:
            raise AssertionError("Stale upload accepted")
        assert send("publish", {**req, "title": "v2"}, base=1)["version"] == 2
        assert send("publish", dict(id="d", title="D"), base=0)["version"] == 1
        case = dict(
            id="tc",
            title="Case",
            steps=["Check"],
            expected_result="OK",
            checks=[
                dict(
                    kind="browser",
                    metric="browser_assertion",
                    expression="visible",
                    step_index=0,
                    requirement=dict(id="sample", version=1, criterion_id="c"),
                )
            ],
        )
        send("publish", case, base=0)
        assert send("test_case") and send("dataset")
        assert isinstance(send("tasks"), list)
        dev = dict(installation=secrets.token_hex(16))
        node = send("register", dev)["id"]
        assert not send("pulse", dev)["jobs"]
        assert any(n["id"] == node and n["online"] for n in send("nodes"))
        rule, variants, _ = fixture("refund")
        send("queue", dict(node=node, rule=rule, candidate=variants["late_dispatch"]))
        job = send("pulse", dev)["jobs"][0]
        try:
            send("complete", {**dev, "task": job["id"], "result": {"gate": "PASS"}})
        except ValueError as e:
            assert "422" in str(e)
        else:
            raise AssertionError("Unverified result accepted")
        assert send("evaluate", job=job, **dev)["gate"] == "BLOCK"
        assert not send("pulse", dev)["jobs"]
        assert send("jobs")[0]["result"]["gate"] == "BLOCK"
        send("logout", {})
        print(
            "OK: three asset types, version conflict, AI list, node heartbeat, verified remote job"
        )
    finally:
        service.should_exit = True
        thread.join(8)


if __name__ == "__main__":
    os.environ["TESTOS_AUTH_MODE"] = "local"
    bins = Path(os.getenv("TESTOS_POSTGRES_BIN", "C:/Programs/PostgreSQL/18/bin"))
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        secret = secrets.token_urlsafe(24)
        (root / "pw").write_text(secret)
        db = str(root / "pg")
        n = port()

        def run(*args: str | Path) -> None:
            subprocess.run(args, check=True, stdout=subprocess.DEVNULL)

        run(
            bins / "initdb.exe",
            "-D",
            db,
            "-U",
            "trial",
            "--pwfile=" + str(root / "pw"),
            "--auth=scram-sha-256",
            "--encoding=UTF8",
            "--locale=C",
        )
        run(
            bins / "pg_ctl.exe", "start", "-D", db, "-l", root / "log", "-o", f"-h 127.0.0.1 -p {n}"
        )
        try:
            os.environ["DATABASE_URL"] = (
                f"postgresql+psycopg://trial:{secret}@127.0.0.1:{n}/postgres"
            )
            run(sys.executable, "-m", "alembic", "upgrade", "head")
            verify()
        finally:
            run(bins / "pg_ctl.exe", "stop", "-D", db, "-m", "fast")
