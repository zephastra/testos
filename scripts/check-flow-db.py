"""Opt-in real PG/MySQL flow checks on private throwaway loopback databases."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from testos_cli import flow_observer as observer


@contextmanager
def server(engine, image):
    if engine not in ("postgresql", "mysql"):
        raise ValueError("Unknown driver")
    pg = engine == "postgresql"
    name = "testos-flow-" + uuid4().hex[:16]
    internal = "5432" if pg else "3306"
    runtime = "docker" if os.environ.get("TESTOS_CHECK_DOCKER") == "1" else "podman"
    secret = secrets.token_hex(20)
    admin = "POSTGRES_PASSWORD" if pg else "MYSQL_ROOT_PASSWORD"
    env = {**os.environ, admin: secret, "MYSQL_PWD": secret, "PGPASSWORD": secret}

    def command(*args, query=None):
        return subprocess.run(
            [runtime, *args],
            env=env,
            input=query,
            text=True,
            capture_output=True,
            timeout=60,
            check=True,
        ).stdout.strip()

    args = ["-e", admin, "-e", "POSTGRES_DB=testos_lab" if pg else "MYSQL_DATABASE=testos_lab"]
    cmd = (
        [
            "-e",
            "PGPASSWORD",
            name,
            "psql",
            "-U",
            "postgres",
            "-Atq",
            "-v",
            "ON_ERROR_STOP=1",
            "testos_lab",
        ]
        if pg
        else ["-e", "MYSQL_PWD", name, "mysql", "-uroot", "-Ns", "testos_lab"]
    )
    command(
        "run",
        "--detach",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "-p",
        "127.0.0.1::" + internal,
        *args,
        image,
    )
    try:

        def sql(query):
            return command("exec", "-i", *cmd, query=query)

        port = int(command("port", name, internal).split(":")[-1])
        for _ in range(75):
            try:
                if (
                    command("exec", name, "cat", "/proc/1/comm") == ("postgres" if pg else "mysqld")
                    and sql("SELECT 1;") == "1"
                ):
                    break
            except subprocess.CalledProcessError:
                pass
            time.sleep(1)
        else:
            raise TimeoutError("Server not ready")
        password = secrets.token_hex(20)
        writer = secrets.token_hex(20)
        sql("""CREATE TABLE stock(id INTEGER PRIMARY KEY, qty INTEGER, cost DECIMAL(28,19));
            CREATE TABLE events(id INTEGER PRIMARY KEY, item INTEGER REFERENCES stock(id));
            INSERT INTO stock VALUES (1,10,3.0000000000000000001);""")
        for role, pwd, grants in (
            ("monitor_test", password, "SELECT"),
            ("app_test", writer, "SELECT,UPDATE,INSERT,DELETE"),
        ):
            if pg:
                sql(
                    f"CREATE ROLE {role} LOGIN PASSWORD '{pwd}'; "
                    f"GRANT {grants} ON stock,events TO {role};"
                )
            else:
                sql(
                    f"CREATE USER '{role}'@'%' IDENTIFIED BY '{pwd}'; "
                    f"GRANT {grants} ON testos_lab.* TO '{role}'@'%';"
                )
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp).resolve()
            root = base / "project"
            root.mkdir()
            credential = base / "local-reader"
            credential.write_text(password, encoding="utf8")
            cfg = observer.Observer(
                password_file=str(credential),
                project=str(root),
                origin="http://127.0.0.1:17000",
                port=port,
                engine=engine,
                user="monitor_test",
                database="testos_lab",
                tables={"stock": ["id", "qty", "cost"], "events": ["id", "item"]},
            )
            # Restoring all of os.environ deletes unrelated empty values on Windows.
            previous = os.environ.get("TESTOS_PROJECT_HOME")
            os.environ["TESTOS_PROJECT_HOME"] = str(base / "history")
            try:
                yield cfg, root, sql, writer
            finally:
                if previous is None:
                    os.environ.pop("TESTOS_PROJECT_HOME", None)
                else:
                    os.environ["TESTOS_PROJECT_HOME"] = previous
    finally:
        command("stop", "--time", "5", name)


def from_client(root, path, engine):
    """Drive inventory, draft, local approval, execution and reconnect through stdio."""
    import asyncio
    import tomllib

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from testos_cli.local_retest import read, write
    from testos_cli.main import app
    from typer.testing import CliRunner

    profiles = [
        tomllib.loads((path / "codex.toml").read_text("utf8"))["mcp_servers"]["testos"],
        read(path / "workbuddy.json")["mcpServers"]["testos"],
        read(path / "openclaw.json")["mcp"]["servers"]["testos"],
    ]

    async def call(index, *actions):
        cfg = StdioServerParameters(
            **profiles[index], env={"TESTOS_PROJECT_HOME": os.environ["TESTOS_PROJECT_HOME"]}
        )
        async with stdio_client(cfg) as pipes, ClientSession(*pipes) as client:
            await client.initialize()
            for name, arguments in actions:
                result = await client.call_tool(name, arguments)
                assert not result.isError, name
                text = result.content[0].text
                assert all(
                    x not in text
                    for x in (
                        "stock",
                        "events",
                        "local-reader",
                        "monitor_test",
                        "delta",
                        "/stock",
                        str(root),
                    )
                )
                response = json.loads(text)
        return response

    def schema(field):
        return {
            "content": {
                "application/json": {
                    "schema": dict(
                        type="object", required=[field], properties={field: dict(type="integer")}
                    )
                }
            }
        }

    check = {"responses": {"200": schema("id")}}
    write(
        root / "openapi.json",
        {
            "openapi": "3.0.0",
            "paths": {
                "/stock": {"get": check},
                "/stock/{id}": {
                    "parameters": [{"in": "path", "name": "id", "schema": {"type": "integer"}}],
                    "patch": dict(requestBody=schema("delta"), **check),
                    "get": check,
                },
                "/events": {"delete": check},
            },
        },
    )
    proposal = "propose_test_plan"
    reply = asyncio.run(
        call(
            0,
            (proposal, dict(objective="sequence")),
            (proposal, dict(objective="sequence", operations=[1, 2, 3, 4], parallel_step=2)),
        )
    )
    assert reply["database"] == engine and reply["execution"] == "NOT_RUN"
    answers = [
        "y",
        "-",
        2,
        0,
        1,
        1,
        "update stock id=1 qty=8 | insert events id=1 item=1 | insert events id=2 item=1",
        1,
        1,
        "update stock id=1 qty=10 | delete events id=1 item=1 | delete events id=2 item=1",
        "y",
        "y",
    ]
    approved = CliRunner().invoke(
        app, ["review-next", "--connection", str(path)], input="\n".join(map(str, answers)) + "\n"
    )
    assert approved.exit_code == 0, (approved.output[-300:], approved.exception)
    run = asyncio.run(call(1, ("inspect_test", {}), ("run_test", {})))
    assert run["gate"] == "PASS", run
    result = asyncio.run(call(2, ("test_result", {})))
    assert result["receipt"] == run["receipt"]
    print(
        json.dumps(
            dict(
                engine=engine,
                stdio_profiles=3,
                selection="sequence",
                gate=result["gate"],
                reconnected=True,
                external_clients=False,
            )
        ),
        flush=True,
    )


def scenario(cfg, root, sql, writer):
    import threading
    from contextlib import closing
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from testos_cli import connection
    from testos_cli.local_retest import write
    from testos_cli.main import app
    from typer.testing import CliRunner

    counters = []
    both = threading.Barrier(2, timeout=8)
    broken = True

    def connect():
        params = dict(host="127.0.0.1", port=cfg.port, user="app_test", password=writer)
        if cfg.engine == "postgresql":
            import psycopg

            return psycopg.connect(dbname=cfg.database, **params)
        import pymysql

        return pymysql.connect(database=cfg.database, **params)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def call(self):
            with closing(connect()) as db, db.cursor() as cur:
                cur.execute("SELECT qty FROM stock WHERE id=1")
                qty = cur.fetchone()[0]
                if self.command == "PATCH":
                    assert self.path == "/stock/1"
                    assert self.rfile.read(int(self.headers["Content-Length"])) == b'{"delta":1}'
                    number = both.wait() + 1
                    if broken:
                        cur.execute("UPDATE stock SET qty=%s WHERE id=1", (qty - 1,))
                    else:
                        cur.execute("UPDATE stock SET qty=qty-1 WHERE id=1")
                    cur.execute("INSERT INTO events VALUES(%s,1)", (number,))
                elif self.command == "DELETE":
                    cur.execute("DELETE FROM events")
                    cur.execute("UPDATE stock SET qty=10 WHERE id=1")
                db.commit()
            counters.append(self.command)
            payload = json.dumps(dict(id=1, qty=qty)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = do_PATCH = do_DELETE = call

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
        cfg.origin = f"http://127.0.0.1:{http.server_port}"
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def effects(change, quantity):
            return [
                dict(table="stock", row=dict(id="1", qty=quantity), change="update"),
                *[
                    dict(table="events", row=dict(id=k, item="1"), change=change)
                    for k in ("1", "2")
                ],
            ]

        steps = [
            dict(method="GET", check=dict(path="/stock", expect=dict(id=1, qty=10))),
            dict(
                method="PATCH",
                workers=2,
                body=dict(delta=1),
                check=dict(
                    path="/stock/{id}", previous_id="id", allowed_ids=[1], expect=dict(id=1)
                ),
                effects=effects("insert", "8"),
            ),
            dict(
                method="GET",
                source=1,
                check=dict(
                    path="/stock/{id}", previous_id="id", allowed_ids=[1], expect=dict(id=1, qty=8)
                ),
            ),
            dict(
                method="DELETE",
                check=dict(path="/events", expect=dict(id=1)),
                effects=effects("delete", "10"),
            ),
        ]
        try:
            file = root / "testos.json"
            write(
                file,
                dict(
                    format="agent-plan/3",
                    sequence=dict(origin=cfg.origin, observer=cfg.engine, steps=steps),
                ),
            )
            path = root.parent / "link"
            connection.start(path, root)
            link = connection.operator(path)
            write(path / "target.json", dict(origin=cfg.origin, connection=link.pin))
            bind = CliRunner().invoke(
                app,
                [
                    "setup-observer",
                    cfg.engine,
                    str(cfg.port),
                    cfg.database,
                    cfg.user,
                    "--connection",
                    str(path),
                    "--password-file",
                    cfg.password_file,
                    *[
                        flag
                        for t, cols in cfg.tables.items()
                        for col in cols
                        for flag in ("--column", t + "." + col)
                    ],
                ],
                input="y\n",
            )
            assert bind.exit_code == 0, (bind.output, bind.exception)
            assert observer.configured(root, cfg.origin) == cfg

            def execute(retest):
                preview = connection.publish(link, None, retest, None, False)
                connection.publish(link, None, retest, preview["approval_digest"], False)
                link.inspect()
                result = link.run()
                assert result["receipt"] == link.result()["receipt"]
                assert writer not in json.dumps(result) and "stock" not in json.dumps(result)
                return result

            first = execute(False)
            stage = first["stages"][0]
            assert stage["gate"] == "BLOCK" and stage["recovery"] == "REQUIRED", stage
            race = stage["steps"][1]
            assert race["reason"] == "database" and race["batch"]["overlap_ns"] > 0, race
            assert [r["http_status"] for r in race["calls"]] == [200, 200]
            assert any(row["mismatched_columns"] == [3] for row in race["tables"])
            assert counters == ["GET", "PATCH", "PATCH"] and sql("SELECT qty FROM stock;") == "9"
            assert link.propose_retest()["state"] == "RECOVERY_REQUIRED"

            def confirm():
                return CliRunner().invoke(
                    app, ["confirm-recovery", "--project", str(root)], input="y\n"
                )

            assert confirm().exit_code != 0
            assert link.propose_retest()["state"] == "RECOVERY_REQUIRED"
            sql("DELETE FROM events; UPDATE stock SET qty=10 WHERE id=1;")
            confirmed = confirm()
            assert confirmed.exit_code == 0, (confirmed.output, confirmed.exception)
            assert link.propose_retest()["state"] == "NEEDS_APPROVAL"
            broken = False
            final = execute(True)
            assert final["gate"] == "PASS" and final["stages"][0]["recovery"] == "UNCHANGED", final
            assert link.active().ticket["previous_sha"] == first["receipt"]
            assert link.analyze_changes()["regression_review"]["candidates"]
            assert (
                sql("SELECT qty FROM stock;") == "10" and sql("SELECT count(*) FROM events;") == "0"
            )
            print(
                json.dumps(
                    dict(
                        engine=cfg.engine,
                        fail=first["gate"],
                        reason=race["reason"],
                        concurrent=race["batch"],
                        later=[s["status"] for s in stage["steps"][2:]],
                        expected=8,
                        observed=9,
                        recovery="confirmed",
                        linked_retest=final["gate"],
                        baseline="restored",
                        requests=len(counters),
                    )
                ),
                flush=True,
            )
            from_client(root, path, cfg.engine)
            assert len(counters) == 13 and sql("SELECT qty FROM stock;") == "10"
        finally:
            http.shutdown()
            thread.join()


def check(engine, image):
    with server(engine, image) as (cfg, root, sql, writer):
        first = observer.capture(cfg)
        assert first.digest() == observer.capture(cfg).digest()
        assert first.keys == {"stock": ["id"], "events": ["id"]}
        sql("UPDATE stock SET cost=3.0000000000000000002 WHERE id=1;")
        assert first.digest() != observer.capture(cfg).digest()
        sql("UPDATE stock SET cost=3.0000000000000000001 WHERE id=1;")
        assert first.digest() == observer.capture(cfg).digest()
        with tempfile.TemporaryDirectory() as store:
            path = Path(store).resolve() / "writer"
            path.write_text(writer, encoding="utf8")
            try:
                observer.capture(
                    cfg.model_copy(update={"user": "app_test", "password_file": str(path)})
                )
            except ValueError:
                pass
            else:
                raise AssertionError("Writer accepted")
        print(json.dumps(dict(engine=engine, precision=True, writer_refused=True)), flush=True)

        scenario(cfg, root, sql, writer)


if __name__ == "__main__":
    check(*sys.argv[1:])
