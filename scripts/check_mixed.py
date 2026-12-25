"""Use the packaged desktop adapter to check Swagger UI's local read-only configuration."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4


def verify(url: str, init: bytes, root: Path, received: list[str]) -> None:
    bundle = Path(os.environ["TESTOS_FLOW_PACKAGE"]).resolve()
    home = (root / ("mixed-" + uuid4().hex[:10])).resolve()
    project = home / "catalog"
    project.mkdir(parents=True)
    print("Mixed evidence", home, flush=True)
    env = {**os.environ, "LOCALAPPDATA": str(home), "TESTOS_PROJECT_HOME": str(home / "projects")}
    for name in ("TESTOS_NODE_CATALOG", "TESTOS_NODE_HOME", "TESTOS_FLOW_HOME"):
        env.pop(name, None)
    command = [
        str(bundle / "runtime/python.exe"), "-I", "-B", "-X", "utf8", "-S", "resources/bridge.py"
    ]
    if os.name != "nt":
        # Use the same Python files without the Windows runtime, browser or native shell.
        import playwright

        modules = home / "modules"
        for name in ("testos_cli", "testos_kernel", "testos_gui"):
            shutil.copytree(bundle / "modules" / name, modules / name)
        env["PATH"] = str(Path(playwright.__file__).parent / "driver") + os.pathsep + env["PATH"]
        command = [
            sys.executable, "-I", "-B", "-c",
            "import json,sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
            "from testos_cli.flow_worker import control;"
            "from testos_cli.project_center import inspect;"
            "req=json.load(sys.stdin);root=Path(req['root']);"
            "out=inspect(root) if req['op']=='inspect' else "
            "control(root.parent/'ui-runs',req,desktop=True);print(json.dumps(dict(data=out)))",
            str(modules),
        ]

    def call(op: str = "ui_tour", **req: Any) -> dict[str, Any]:
        proc = subprocess.run(
            command,
            cwd=bundle,
            input=json.dumps(dict(req, op=op, root=str(project), project=str(project))).encode(),
            capture_output=True,
            timeout=45,
            check=True,
            env=env,
        )
        value = json.loads(proc.stdout)
        assert "data" in value, value
        return value["data"]

    if os.name == "nt":
        catalog = call(action="engine_list", engine="node")
        assert catalog["bundled"]
        node = catalog["versions"][0]
        call(action="engine_install", engine="node", version=node["version"], sha=node["sha"])
    (project / "catalog.test.mjs").write_text(
        "import test from 'node:test';\nimport assert from 'node:assert/strict';\n"
        "import config from './catalog.mjs';\n"
        "test('read only catalog',()=>{assert.deepEqual(config.supportedSubmitMethods,[]);"
        "assert.equal(config.validatorUrl,null);"
        "assert.equal(config.spec.paths['/books'].get.operationId,'listBooks')});\n"
    )
    config = b"const SwaggerUIBundle = x => x; export default " + init
    results = []
    for broken in (True, False):
        (project / "catalog.mjs").write_bytes(
            config.replace(b"listBooks", b"wrongOperation") if broken else config
        )
        plan = call("inspect")["suite"]
        steps = [
            dict(suite=plan["id"], after=[]),
            dict(
                after=[0],
                url=url,
                mobile=True,
                dark=True,
                assets=["/init.js", "/swagger-ui.css", "/swagger-ui-bundle.js"],
            ),
        ]
        job = call(action="job_submit", steps=steps)
        deadline = time.monotonic() + 150
        while job["status"] not in ("REVIEW", "FINISHED") and time.monotonic() < deadline:
            time.sleep(1)
            job = call(action="job_status", key=job["key"])
        statuses = [r["status"] for r in job["results"]]
        print("Mixed result", job["status"], statuses, flush=True)
        results.append(
            dict(
                status=job["status"],
                plan=job["fingerprint"],
                checks=[
                    call(action="job_report", ticket=r["ticket"], key=job["key"])
                    for r in job["results"]
                    if r.get("sha")
                ],
            )
        )
        (home / "comparison.json").write_text(json.dumps(results, indent=2), encoding="utf8")
        assert statuses == (["BLOCK", "SKIPPED"] if broken else ["PASS", "OBSERVED"]), job[
            "results"
        ]
        if broken:
            assert not received and job["status"] == "REVIEW"
        else:
            assert job["status"] == "FINISHED" and "/books" not in received
            assert set(received) == {"/", *steps[1]["assets"]}
    assert results[0]["plan"] != results[1]["plan"]
    received.clear()
