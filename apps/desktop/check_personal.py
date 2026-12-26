"""Exercise the installed bridge without personal credentials or external tools."""

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

import desk_samples

folder = Path(sys.argv[1]).resolve()
rule = "A reading must exceed threshold 10 to trigger."
secret = uuid.uuid4().hex
calls: list[str] = []


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        assert self.path == "/v1/chat/completions"
        assert self.headers.get("Authorization") == "Bearer " + secret
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        messages = body["messages"]
        prompt = messages[0]["content"]
        calls.append(prompt)
        value: Any = "OK"
        if prompt.startswith("Create"):
            value = dict(basis=rule, steps=["Check 10"], gaps=[])
        elif prompt.startswith("Summarize"):
            value = dict(evidence="#1", observation="Failure", next="Check evidence")
        elif prompt.startswith("Generate"):
            value = dict(cases=[dict(basis=rule, args=[i], expected=i > 10) for i in (9, 10, 11)])
        if prompt.startswith("Inspect only"):
            assert messages[1]["content"][1]["image_url"]["url"].startswith(
                "data:image/png;base64,"
            )
            value = "reviewed"
        encoded = json.dumps(
            dict(choices=[dict(finish_reason="stop", message=dict(content=json.dumps(value)))])
        ).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(encoded)


with (
    tempfile.TemporaryDirectory() as temp,
    ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
):
    Thread(target=server.serve_forever, daemon=True).start()
    env = dict(
        os.environ,
        LOCALAPPDATA=temp,
        TESTOS_PROJECT_HOME=temp,
        PATH=os.environ["SystemRoot"] + "/System32",
    )

    def send(fail: bool = False, **req: Any) -> Any:
        out = subprocess.run(
            [folder / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"],
            cwd=folder,
            env=env,
            input=json.dumps(req).encode(),
            capture_output=True,
            timeout=75,
            check=True,
        )
        assert secret.encode() not in out.stdout + out.stderr
        data = json.loads(out.stdout)
        if fail:
            assert "error" in data
            return None
        assert "data" in data, data
        return data["data"]

    samples = Path(temp) / "samples"
    desk_samples.create(samples)
    trial = str(samples / "project-example")
    begin = time.monotonic()
    start = send(op="startup", smoke=False)
    assert "projects" not in start and "probe" not in start
    project = send(op="inspect", root=trial)
    ready = time.monotonic() - begin
    ticket = str(uuid.uuid4())
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(
            send, op="suite", root=trial, key=project["suite"]["id"], ticket=ticket
        )
        events = []
        while not future.done():
            event = send(op="progress", ticket=ticket)
            if event:
                events.append(event)
            time.sleep(0.1)
        result = future.result()
        assert events and all(0 <= e["done"] < e["total"] for e in events)
        assert not send(op="progress", ticket=ticket)
    assert result["gate"] == "BLOCK" and Path(result["path"]).is_file(), result["gate"]
    print(f"Bridge ready {ready:.2f}s, sample report {time.monotonic() - begin:.2f}s", flush=True)
    url = f"http://127.0.0.1:{server.server_port}/v1"
    profile: dict[str, Any] = dict(op="models", action="save", model="fixture", url=url)
    key = send(**profile, secret=secret)["active"]
    send(**profile, id=key)
    send(**dict(profile, url=url + "/other", id=key, fail=True))
    assert secret.encode() not in (Path(temp) / "TestOS/providers.db").read_bytes()
    second = send(**profile)["items"]
    other = next(x["id"] for x in second if x["id"] != key)
    assert send(op="models", action="default", id=other)["active"] == other
    assert send(op="probe", id=key)["ok"]
    req = dict(op="assistant", id=key, task="plan", payload=dict(goal=rule))
    digest = send(**req)["digest"]
    assert len(calls) == 1
    send(**profile, id=key)
    send(**req, digest=digest, fail=True)
    assert len(calls) == 1
    assert send(**req, digest=send(**req)["digest"])["steps"]
    req.update(task="diagnose", payload=dict(observations={"#1": dict(status="BLOCK")}))
    assert send(**req, digest=send(**req)["digest"])["evidence"] == "#1"
    req.update(payload=dict(observations={}))
    send(**req, digest=send(**req)["digest"], fail=True)
    root = str(samples / "mutation-example")
    p = send(op="inspect", root=root)
    ai = dict(op="ai", id=key, root=root, target=p["targets"][0], snapshot=p["snapshot"], text=rule)
    draft = send(**ai, digest=send(**ai)["digest"])
    assert draft["key"] and draft["code"]
    extra = send(op="extra", root=root, key=draft["key"])
    assert extra["gate"] == "PASS" and extra["counts"]["DETECTED"] == 1
    saved = send(op="report", root=root, path=extra["path"])
    assert saved["gate"] == extra["gate"] and saved["counts"] == extra["counts"]
    send(op="models", action="default", id=key)
    demo: dict[str, Any] = dict(op="ui_tour", sample=True, pixels=True)
    plan = send(**demo, action="preview")
    tour = send(**demo, action="run", ticket=plan["ticket"], approved=plan["digest"])
    node = tour["report"]["runs"][0]["nodes"][0]
    ref = dict(op="ui_tour", ticket=plan["ticket"], key=node["key"], sha=node["sha256"])
    approved = send(**ref, action="provider")["digest"]
    assert "reviewed" in send(**ref, action="vision", approved=approved)["review"]
    for item in (key, other):
        send(op="models", action="remove", id=item)
    assert not send(op="models")["items"]
    server.shutdown()
    print("Personal model, consent, offline report, diagnosis and draft OK")
