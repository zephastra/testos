import json
import os
import shutil
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import pytest
from testos_cli import engine_store, flow_worker


def test_project_code_never_runs_via_pairing(tmp_path, monkeypatch):
    from testos_cli.project_center import inspect

    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "records"))
    monkeypatch.setenv("TESTOS_FLOW_HOME", str(tmp_path / "team"))
    root = tmp_path / "trusted"
    root.mkdir()
    test = root / "test_local.py"
    test.write_text("def test_local(): assert True")
    plan = inspect(root)["suite"]["id"]
    launches = []
    monkeypatch.setattr(flow_worker, "launch", lambda *args: launches.append(args))
    req = dict(
        action="job_submit",
        project=str(root),
        steps=[
            dict(suite=plan, after=[]),
            dict(url="http://127.0.0.1:1/", dark=False, mobile=False, after=[0]),
        ],
    )
    control = flow_worker.control
    with pytest.raises(ValueError):
        control(tmp_path, req)
    job = control(tmp_path, req, desktop=True)
    assert job["key"].startswith("local-") and not (tmp_path / "team").exists()
    read = dict(project=str(root), action="job_status", key=job["key"])
    with pytest.raises(ValueError):
        control(tmp_path, read)
    test.write_text("def test_local(): assert False")
    flow_worker.work(*launches[0])
    result = control(tmp_path, read, desktop=True)
    assert [r["status"] for r in result["results"]] == ["INCOMPLETE", "SKIPPED"]


def test_transfer_and_stale_owner(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_FLOW_HOME", str(tmp_path / "shared"))
    launches = []
    monkeypatch.setattr(flow_worker, "launch", lambda *args: launches.append(args))
    step = dict(url="http://127.0.0.1:4321/", mobile=False, dark=False, after=[])
    a, b = tmp_path / "a", tmp_path / "b"
    control = flow_worker.control
    with pytest.raises(ValueError):
        control(a, dict(action="job_submit", steps=[dict(step, after=[0])]))
    first = control(a, dict(action="job_submit", steps=[step, dict(step, after=[0])]))
    paused = control(a, dict(first, action="job_pause"))
    with pytest.raises(ValueError):
        control(b, dict(paused, action="job_resume", steps=[step]))
    resumed = control(b, dict(paused, action="job_resume"))
    assert resumed["status"] == "READY"
    with pytest.raises(ValueError):
        control(a, dict(paused, action="job_resume"))
    flow_worker.work(*launches[0])
    folder, owner = launches[1]
    i, state = flow_worker.latest(folder)
    assert state["owner"] == owner and i == resumed["revision"]
    with pytest.raises(FileExistsError):
        flow_worker.publish(folder, i, state)
    flow_worker.publish(folder, i + 1, dict(state, status="RUNNING", ticket="a" * 32))
    pending = control(b, dict(resumed, action="job_pause", revision=i + 1))
    abandoned = control(b, dict(pending, action="job_abandon"))
    control(a, dict(abandoned, action="job_resume"))
    flow_worker.work(*launches[-1])
    result = control(b, dict(first, action="job_status"))
    assert result["status"] == "REVIEW"
    assert [s["status"] for s in result["results"]] == ["INCOMPLETE", "SKIPPED"]


@pytest.mark.skipif(not os.getenv("TESTOS_FLOW_PACKAGE"), reason="Requires Windows bundle")
@pytest.mark.parametrize("paired", [False, True])
def test_closed_bridge_and_handoff(tmp_path, monkeypatch, paired):
    bundle = Path(os.environ["TESTOS_FLOW_PACKAGE"]).resolve()
    release, started = Event(), Event()
    visits = []

    class Page(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            if self.path in ("/first", "/second"):
                visits.append(self.path)
            if self.path == "/first":
                started.set()
                release.wait(10)
            data = b'<!doctype html><html lang="en"><title>Orders</title><h1>Orders</h1></html>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def send(device, **req):
        proc = subprocess.run(
            [bundle / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"],
            env={
                **os.environ,
                "LOCALAPPDATA": str(tmp_path / device),
                "TESTOS_FLOW_HOME": str(tmp_path / "shared"),
            },
            input=json.dumps(dict(req, op="ui_tour")).encode(),
            cwd=bundle,
            capture_output=True,
            timeout=12,
            check=True,
        )
        payload = json.loads(proc.stdout)
        assert "data" in payload, payload
        return payload["data"]

    def wait(key, status):
        for _ in range(60):
            row = send("b", key=key, action="job_status")
            if row["status"] == status:
                return row
            if row["status"] == "REVIEW":
                break
            time.sleep(0.25)
        pytest.fail(str(row))

    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"
        steps = [
            dict(url=base + path, after=deps, dark=False, mobile=False)
            for path, deps in [("/first", []), ("/second", [0])]
        ]
        try:
            submitted = send("a", action="job_submit", steps=steps)
            key = submitted["key"]
            assert started.wait(15), send("b", action="job_status", key=key)
            # Do not cold-start two Python runtimes while blocking browser navigation.
            monkeypatch.setenv("TESTOS_FLOW_HOME", str(tmp_path / "shared"))
            running = flow_worker.control(tmp_path, dict(action="job_status", key=key))
            assert running["status"] == "RUNNING"
            paused_job = flow_worker.control(tmp_path, dict(running, action="job_pause"))
            assert paused_job["status"] == "PAUSING"
            release.set()
            paused = wait(key, "PAUSED")
            assert paused["results"][0]["status"] == "OBSERVED", paused
            before = list(visits)
            if paired:
                import httpx
                from testos_cli.ui_connect import server as connect

                origin = "http://localhost:3001"
                monkeypatch.setenv("TESTOS_FLOW_HOME", str(tmp_path / "shared"))
                monkeypatch.delenv("TESTOS_FLOW_BACKGROUND", raising=False)
                with connect(origin, "local-trial", tmp_path / "web", 0) as runner:
                    Thread(target=runner.serve_forever, daemon=True).start()
                    try:
                        target = f"http://127.0.0.1:{runner.server_port}/tour"
                        headers = {"Origin": origin, "Authorization": "Bearer local-trial"}
                        with httpx.Client(trust_env=False, headers=headers) as client:
                            body = dict(paused, action="job_resume")
                            assert client.post(target, json=body).status_code == 403
                            monkeypatch.setenv("TESTOS_FLOW_BACKGROUND", "1")
                            assert client.post(target, json=body).status_code == 200
                            assert client.post(target, json=body).status_code == 422
                    finally:
                        runner.shutdown()
            else:
                send("b", **dict(paused, action="job_resume"))
            finished = wait(key, "FINISHED")
            assert finished["results"][0] == paused["results"][0]
            assert visits == before + ["/second"]
            for row in finished["results"]:
                data = send("b", action="job_report", key=key, ticket=row["ticket"])
                assert data["status"] == "OBSERVED"
        finally:
            release.set()
            server.shutdown()


@pytest.mark.skipif(os.name != "nt" or not shutil.which("node"), reason="Windows Node.js")
def test_managed_node(tmp_path, monkeypatch):
    from testos_cli.runtime_review import trial

    node = Path(shutil.which("node"))
    version = subprocess.check_output([node, "--version"], text=True).strip().removeprefix("v")
    pin = engine_store.digest(node)
    catalog = tmp_path / "source/catalog.json"
    folder = catalog.parent / version
    folder.mkdir(parents=True)
    shutil.copyfile(node, folder / "node.exe")
    catalog.write_text(json.dumps({version: pin}))
    monkeypatch.setenv("TESTOS_NODE_CATALOG", str(catalog))
    monkeypatch.setenv("TESTOS_NODE_HOME", str(tmp_path / "node"))
    req = dict(engine="node", version=version, sha=pin)
    base = tmp_path / "k6"
    engine_store.packages(base, dict(req, action="engine_install"))
    binary = Path(engine_store.selected_node())
    assert binary == tmp_path / "node" / version / "node.exe"
    case = tmp_path / "sample.test.cjs"
    case.write_text("require('node:test')('add',()=>require('node:assert').equal(1+1,2))")
    subprocess.run([binary, "--test", case], check=True, timeout=15)
    plan = dict(
        source=case.name, test=case.name, driver="node:test", supplement=None, managed_node=pin
    )
    assert trial(plan, {case.name: case.read_bytes()}, None)["status"] == "PASS"
    engine_store.packages(base, dict(req, action="engine_deactivate", active=version))
    with pytest.raises(ValueError, match="package changed"):
        trial(plan, {case.name: case.read_bytes()}, None)
    engine_store.packages(base, dict(req, action="engine_remove"))
    assert not binary.exists() and not base.exists()


@pytest.mark.skipif(os.name != "nt" or not shutil.which("node"), reason="Windows Node.js")
def test_two_real_node_builds(tmp_path, monkeypatch):
    from testos_cli.runtime_review import trial

    playwright = pytest.importorskip("playwright")
    binaries = [Path(shutil.which("node")), Path(playwright.__file__).parent / "driver/node.exe"]
    if not binaries[1].is_file():
        pytest.skip("Playwright Node.js unavailable")
    versions = [
        subprocess.check_output([node, "--version"], text=True).strip().removeprefix("v")
        for node in binaries
    ]
    if versions[0] == versions[1]:
        pytest.skip("Need two distinct local versions")
    catalog = tmp_path / "source/catalog.json"
    pins = {}
    for version, binary in zip(versions, binaries, strict=True):
        pins[version] = engine_store.digest(binary)
        folder = catalog.parent / version
        folder.mkdir(parents=True)
        shutil.copyfile(binary, folder / "node.exe")
    catalog.write_text(json.dumps(pins))
    monkeypatch.setenv("TESTOS_NODE_CATALOG", str(catalog))
    monkeypatch.setenv("TESTOS_NODE_HOME", str(tmp_path / "node"))

    def change(action, target, active=None):
        return engine_store.packages(
            tmp_path / "k6",
            dict(
                engine="node",
                version=target,
                sha=pins[target],
                active=active,
                action="engine_" + action,
            ),
        )

    a, b = versions
    change("install", a)
    case = "example.test.cjs"
    files = {case: b"require('node:test')('ok',()=>require('node:assert').ok(true))"}
    plan = dict(source=case, test=case, driver="node:test", supplement=None, managed_node=pins[a])
    assert change("install", b, a)["previous"] == a
    with pytest.raises(ValueError, match="package changed"):
        trial(plan, files, None)
    assert change("rollback", a, b)["active"] == a
    assert trial(plan, files, None)["status"] == "PASS"
    change("remove", b, a)
    change("deactivate", a, a)
    assert all(not row["installed"] for row in change("remove", a)["versions"])
