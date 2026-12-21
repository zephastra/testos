"""Collect one or four bounded k6 segments on the same disposable local service."""

import argparse
import json
import os
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import psutil


def serve() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/probe":
                self.send_error(404)
                return
            time.sleep(0.005)
            self.send_response(200)
            self.send_header("Content-Length", "5")
            self.end_headers()
            self.wfile.write(b"ready")

        def log_message(self, *args: object) -> None:
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        print(server.server_port, os.getpid(), flush=True)
        server.serve_forever()


def run(folder: Path, segments: int = 1) -> None:
    folder.mkdir(parents=True, exist_ok=False)
    os.environ["TESTOS_PROJECT_HOME"] = str(folder / "history")
    python = [sys.executable, "-I", "-B"]
    target = subprocess.Popen([*python, __file__, "--target"], stdout=subprocess.PIPE, text=True)
    measurement = None
    try:
        assert target.stdout
        port, pid = map(int, target.stdout.readline().split())
        process = psutil.Process(pid)
        if pid != target.pid and process.ppid() != target.pid:
            raise RuntimeError("Unexpected service identity")
        cmd = [
            *python,
            "-m",
            "testos_cli.main",
            "performance",
            f"http://127.0.0.1:{port}/probe",
            "--contains",
            "ready",
            "--profile",
            "soak",
            "--users",
            "1",
            "--seconds",
            "1800",
            "--project",
            str(folder),
        ]
        preview = subprocess.check_output(cmd, timeout=30)
        (folder / "preview.json").write_bytes(preview)
        plan = json.loads(preview)
        assert plan["duration_seconds"] == 1800 and plan["profile"] == "soak"
        invalid = []
        (folder / "collection.json").write_text(
            json.dumps(
                dict(
                    segments=segments,
                    plan=plan["digest"],
                    seconds=1800,
                    pid=pid,
                    created=process.create_time(),
                )
            ),
            encoding="utf8",
        )
        for index in range(1, segments + 1):
            if not process.is_running() or target.poll() is not None:
                raise RuntimeError("Reference service changed")
            directory = folder if segments == 1 else folder / f"segment-{index}"
            if segments > 1:
                directory.mkdir()
            started = time.monotonic()
            with (
                (directory / "result.json").open("xb") as output,
                (directory / "samples.jsonl").open("x", encoding="utf8") as samples,
            ):
                measurement = subprocess.Popen([*cmd, "--approve", plan["digest"]], stdout=output)
                while measurement.poll() is None:
                    elapsed = time.monotonic() - started
                    if elapsed > 1860:
                        raise TimeoutError("soak watchdog")
                    sample = dict(
                        seconds=round(elapsed, 2),
                        rss=process.memory_info().rss,
                        cpu=process.cpu_times().user + process.cpu_times().system,
                    )
                    print(json.dumps(sample), file=samples, flush=True)
                    try:
                        measurement.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        continue
            result = json.loads((directory / "result.json").read_bytes())
            from testos_cli.load_history import read_measurement

            row = read_measurement(folder, result["id"], result["sha"])
            assert row["timeline"] == result["timeline"]
            assert len(row["timeline"]["windows"]) == 30
            assert row["timeline"]["missing_windows"] == 0
            if result["plan"] != plan["digest"] or measurement.returncode != 2:
                raise RuntimeError("Unexpected result or exit code")
            if (
                result["observations"]["steady_state_seconds"] != 1800
                or time.monotonic() - started < 1800
            ):
                raise RuntimeError("Incomplete measurement")
            print(
                index,
                result["id"],
                result["validity"],
                result["observations"]["request_count"],
                flush=True,
            )
            if result["validity"] != "VALID":
                invalid.append(index)
            elif (
                result["response"] != "PASS"
                or result["performance"] != "NOT_ASSESSED"
                or result["gate"] != "INCONCLUSIVE"
            ):
                raise RuntimeError("Unexpected gate")
        if invalid:
            raise RuntimeError(f"Invalid measurement segments: {invalid}")
    finally:
        if measurement and measurement.poll() is None:
            for child in psutil.Process(measurement.pid).children(recursive=True):
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            measurement.terminate()
            measurement.wait(timeout=10)
        if target.poll() is None:
            if "process" in locals() and process.is_running():
                process.terminate()
            else:
                target.terminate()
        target.wait(timeout=10)


if __name__ == "__main__":
    if sys.argv[1:] == ["--target"]:
        serve()
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("folder", type=Path)
        parser.add_argument("--segments", type=int, choices=(1, 4), default=1)
        args = parser.parse_args()
        run(args.folder.resolve(), args.segments)
