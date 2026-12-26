"""Exercise optional readers on new disposable local containers only."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from testos_cli import connection, monitors, observer_plugins
from testos_cli.local_retest import write
from testos_cli.main import app
from typer.testing import CliRunner


def podman(*args: str) -> str:
    return subprocess.check_output(["podman", *args], text=True, timeout=50).strip()


def start(tmp: Path, profile: monitors.Config) -> connection.Connection:
    os.environ["TESTOS_PROJECT_HOME"] = str(tmp / "records")
    root = tmp / "app"
    root.mkdir()
    connection.start(tmp / "link", root)
    link = connection.operator(tmp / "link")
    observer_plugins.manage(root, "install", profile.mode + "_observer")
    path = tmp / "input.json"
    write(path, profile.model_dump())
    out = CliRunner().invoke(
        app, ["setup-monitor", str(path), "--connection", str(link.root)], input="y\n"
    )
    assert out.exit_code == 0, out.output
    write(root / "testos.json", dict(format="agent-plan/8", monitor=profile.mode))
    return link


def run(link: connection.Connection, expected: str, retry: bool = False) -> None:
    pin = connection.publish(link, None, retry, None, False)["approval_digest"]
    connection.publish(link, None, retry, pin, False)
    assert link.inspect()["state"] == "AVAILABLE"
    report = link.run()
    print(json.dumps(report), flush=True)
    assert report["gate"] == expected


def mongo(tmp: Path, cid: str) -> None:
    from pymongo import MongoClient

    port = int(podman("port", cid, "27017/tcp").split(":")[-1])
    profile = monitors.MongoProfile(
        mode="mongodb", port=port, database="demo", collection="sample", expected_count=2
    )
    with MongoClient(
        "127.0.0.1", port, directConnection=True, serverSelectionTimeoutMS=15000
    ) as db:
        collection = db.demo.sample
        collection.insert_one({"n": 1})
        link = start(tmp, profile)
        run(link, "BLOCK")
        collection.insert_one({"n": 2})
        run(link, "PASS", True)
        collection.drop()
        run(link, "INCONCLUSIVE", True)
        combined(link, collection)


def combined(link, collection):
    """On an isolated copy compare an actual HTTP projection to MongoDB."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from testos_cli.agent_proposal import selection

    class Totals(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path == "/total"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"total":2}')

    with HTTPServer(("127.0.0.1", 0), Totals) as server:
        root = link.project
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            (root / "scope.md").write_text("Both totals must equal two.")
            write(
                link.root / "target.json",
                dict(connection=link.pin, origin=f"http://127.0.0.1:{server.server_port}"),
            )
            schema = dict(
                type="object", required=["total"], properties=dict(total=dict(type="integer"))
            )
            write(
                root / "openapi.json",
                dict(
                    openapi="3.0.0",
                    paths={
                        "/total": dict(
                            get=dict(
                                responses={
                                    "200": dict(content={"application/json": dict(schema=schema)})
                                }
                            )
                        )
                    },
                ),
            )
            write(
                root / "testos-rule.json",
                dict(
                    document="scope.md",
                    line=1,
                    check=dict(kind="count", path="/total", field="total"),
                ),
            )
            suggestion, plan = selection(link, "contract")
            assert suggestion["status"] == "DRAFT", suggestion
            path = root / "observed-plan.json"
            write(path, plan)
            collection.insert_one({"n": 1})
            pin = connection.publish(link, path, False, None, False)["approval_digest"]
            connection.publish(link, path, False, pin, False)
            assert link.inspect()["state"] == "AVAILABLE"
            report = link.run()
            print(json.dumps(report), flush=True)
            assert report["gate"] == "BLOCK" and report["diagnostic"]["failure_positions"] == [
                "database_count",
                "disagreement",
            ]
            collection.insert_one({"n": 2})
            run(link, "PASS", True)
            collection.drop()
            run(link, "INCONCLUSIVE", True)
        finally:
            server.shutdown()
            thread.join()


def container(tmp: Path, cid: str) -> None:
    profile = monitors.ContainerProfile(mode="docker", container=cid, running=True, max_restarts=0)
    link = start(tmp, profile)
    for _ in range(10):
        if monitors.docker(profile)[0]["running"]:
            break
        time.sleep(0.2)
    podman("stop", "--time", "3", cid)
    run(link, "BLOCK")
    podman("start", cid)
    run(link, "PASS", True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["docker", "mongodb"])
    parser.add_argument("image", help="Already cached local MongoDB or Redis image")
    args = parser.parse_args()
    ports = ["-p", "127.0.0.1::27017"] if args.mode == "mongodb" else []
    cid = podman("run", "--pull=never", "--detach", *ports, args.image)
    if not re.fullmatch("[0-9a-f]{64}", cid):
        raise ValueError("Unexpected container ID")
    try:
        with tempfile.TemporaryDirectory() as temp:
            (mongo if args.mode == "mongodb" else container)(Path(temp), cid)
    finally:
        podman("rm", "-f", "-v", cid)
