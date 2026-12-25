"""Opt-in live check of the projection SQL against a disposable, offline database."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from testos_cli.data_job import digest
from testos_cli.relational_snapshot import projection, statement


def run(engine: str, image: str) -> None:
    runtime = "docker" if os.getenv("TESTOS_CHECK_DOCKER") == "1" else "podman"
    pg = engine == "postgresql"
    if not pg and engine != "mysql":
        raise ValueError("Expected postgresql or mysql")
    name = "testos-projection-" + uuid4().hex[:16]
    args = [
        runtime,
        "run",
        "--detach",
        "--rm",
        "--network",
        "none",
        "--pull=never",
        "--name",
        name,
    ]
    args += ["--env", "POSTGRES_HOST_AUTH_METHOD=trust" if pg else "MYSQL_ALLOW_EMPTY_PASSWORD=yes"]
    cmd = (
        ["psql", "-U", "postgres", "-Atq", "-v", "ON_ERROR_STOP=1"]
        if pg
        else ["mysql", "-uroot", "-N", "-s", "--raw", "--default-character-set=utf8mb4", "testos"]
    )
    if not pg:
        args += ["--env", "MYSQL_DATABASE=testos"]
    subprocess.run([*args, image], check=True, capture_output=True, timeout=60)
    try:

        def sql(text: str) -> bytes:
            return subprocess.run(
                [runtime, "exec", "-i", name, *cmd],
                input=text.encode(),
                capture_output=True,
                timeout=20,
                check=True,
            ).stdout.strip()

        for _ in range(60):
            try:
                # Both images run a transient socket server during initialization.
                # Wait for the entrypoint to exec the final server before probing it.
                server = subprocess.check_output(
                    [runtime, "exec", name, "cat", "/proc/1/comm"], timeout=10
                ).strip()
                if server == (b"postgres" if pg else b"mysqld") and sql("SELECT 1;") == b"1":
                    break
            except subprocess.CalledProcessError:
                pass
            time.sleep(1)
        else:
            raise TimeoutError("Local fixture did not start")
        sql("""CREATE TABLE categories(id INTEGER PRIMARY KEY);
            CREATE TABLE records_test(id INTEGER PRIMARY KEY,
               category INTEGER REFERENCES categories(id),
               total DECIMAL(28,19), label VARCHAR(32));
            INSERT INTO categories VALUES (1);
            INSERT INTO records_test VALUES (1,1,3.0000000000000000001,NULL),(2,1,0,'demo');""")
        query = statement(
            engine,
            [
                "categories.id",
                "records_test.id",
                "records_test.category",
                "records_test.total",
                "records_test.label",
            ],
        )
        with tempfile.TemporaryDirectory() as folder:

            def snapshot():
                raw = sql(query)
                file = Path(folder) / "rows.json"
                file.write_bytes(raw)
                return projection(file, digest(raw), {"categories": ["id"], "records_test": ["id"]})

            before = snapshot()
            assert before == snapshot()
            sql("UPDATE records_test SET total=3.0000000000000000002 WHERE id=1;")
            after = snapshot()
            assert before[0] == after[0]
            assert before[2]["categories"] == after[2]["categories"]
            assert len(after[2]["records_test"]) == 2
            assert (
                sum(v != after[2]["records_test"][k] for k, v in before[2]["records_test"].items())
                == 1
            )
        print(json.dumps(dict(engine=engine, stable=True, changed=1, independent_tables=2)))
    finally:
        subprocess.run(
            [runtime, "stop", "--time", "5", name], check=True, timeout=30, capture_output=True
        )


if __name__ == "__main__":
    run(*sys.argv[1:])
