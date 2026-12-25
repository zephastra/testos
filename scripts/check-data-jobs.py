"""Reversible local acceptance run for file comparisons and the optional CLI job."""

import argparse
import json
import shutil
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from testos_cli.local_retest import read, write
from testos_cli.main import app
from typer.testing import CliRunner

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/data-checks"


def invoke(*args, code=0):
    result = CliRunner().invoke(app, list(map(str, args)))
    if result.exit_code != code:
        raise RuntimeError(f"CLI exit {result.exit_code}, expected {code}. {result.output[:360]}")
    return json.loads(result.stdout)


def exercise(root: Path, jobs: bool):
    root = root.absolute()
    root.mkdir()
    for item in EXAMPLE.glob("*"):
        if item.suffix in {".sh", ".json", ".csv"}:
            shutil.copyfile(item, root / item.name)
    summary = {}

    def run(plan, stage, gate, parent=None):
        params = ["data-check", root / plan, root / stage]
        if parent:
            params.extend(
                ["--previous", root / parent, "--previous-sha", summary[parent]["digest"]]
            )
        preview = invoke(*params)
        assert preview["status"] == "PREVIEW" and not (root / stage).exists()
        outcome = invoke(
            *params, "--approve", preview["digest"], code={"PASS": 0, "BLOCK": 1}[gate]
        )
        assert outcome["gate"] == gate and outcome["release"] == "UNDECIDED"
        verified = invoke("data-result", root / stage, outcome["digest"])
        assert verified["gate"] == gate and verified["integrity"] == "VERIFIED"
        assert outcome["approval"] == preview["digest"]
        summary[stage] = outcome
        print(stage, gate, outcome["facts"].get("difference"), flush=True)
        return outcome["facts"]

    run("export.json", "export-fault", "BLOCK")
    (root / "fixed.csv").write_bytes(b"region,total\nB,30\nA,15\n")
    write(root / "fixed.json", read(root / "export.json") | {"export": "fixed.csv"})
    run("fixed.json", "export-retest", "PASS", "export-fault")
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            assert self.path == "/summary"
            hits.append(self.path)
            left, right = (30, 15) if len(hits) == 1 else (15, 30)
            body = json.dumps(
                {
                    "data": {
                        "rows": [{"region": "B", "total": right}, {"region": "A", "total": left}]
                    }
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        path = root / "api.json"
        api = read(path)
        api["api"]["origin"] = "http://127.0.0.1:" + str(server.server_port)
        path.write_text(json.dumps(api), encoding="utf-8")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            failure = run("api.json", "api-fault", "BLOCK")
            assert failure["api"]["steps"][0]["http_status"] == 200
            assert failure["difference"]["changed"] == 2
            run("api.json", "api-retest", "PASS", "api-fault")
            assert len(hits) == 2
        finally:
            server.shutdown()
            worker.join(3)
    if jobs:
        base = read(root / "job.json")
        if sys.platform != "win32":
            base["job"].pop("wsl")
        for stage, script, verdict in (
            ("job-fault", "swap.sh", "BLOCK"),
            ("job-extra", "extra.sh", "BLOCK"),
            ("job-retest", "summary.sh", "PASS"),
        ):
            if script == "extra.sh":
                (root / script).write_bytes(
                    (root / "summary.sh").read_bytes() + b"\nprintf extra > cache\n"
                )
            base["job"]["script"] = script
            plan = stage + ".json"
            write(root / plan, base)
            facts = run(plan, stage, verdict, "job-fault" if stage != "job-fault" else None)
            assert facts["job"]["exit"] == 0 and facts["job"]["cleanup"] == "VERIFIED"
            if stage == "job-fault":
                assert facts["difference"]["changed"] == 2
            if stage == "job-extra":
                assert facts["job"]["entries"] == 4 and facts["difference"]["changed"] == 0
        # Keep the output and file count identical while changing a bundled file in place.
        module = root / "app" / "lib" / "transform.sh"
        module.parent.mkdir(parents=True)
        clean = (root / "summary.sh").read_bytes()
        (root / "launch.sh").write_bytes(b'exec /bin/sh app/lib/transform.sh "$1" "$2"\n')
        base["job"].update(script="launch.sh", sources=["lib/transform.sh"])
        write(root / "bundle.json", base)
        for stage, content, gate, parent in (
            ("bundle-mutated", clean + b"\nprintf changed > app/lib/transform.sh\n", "BLOCK", None),
            ("bundle-retest", clean, "PASS", "bundle-mutated"),
        ):
            module.write_bytes(content)
            facts = run("bundle.json", stage, gate, parent)
            job = facts["job"]
            assert job["cleanup"] == "VERIFIED" and job["exit"] == 0
            assert job["expected_entries"] == job["entries"] == 6
            assert job["sources_unchanged"] == (gate == "PASS")
            assert module.read_bytes() == content and facts["difference"]["changed"] == 0
    write(root / "summary.json", summary)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--approved-job", action="store_true")
    args = parser.parse_args()
    exercise(args.folder, args.approved_job)
