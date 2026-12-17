import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

import psutil
from testos_contracts import PerformanceScenario
from testos_driver_sdk import DriverContext

from .parser import K6RunResult


def selected_binary() -> str:
    home, catalog = os.getenv("TESTOS_K6_HOME"), os.getenv("TESTOS_K6_CATALOG")
    if not home or not catalog:
        return "k6"
    base = Path(home).resolve()
    try:
        version = json.loads((base / "active.json").read_text())["active"]
        pins = json.loads(Path(catalog).read_text(encoding="utf-8-sig"))
        if isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version):
            file = base / version / ("k6.exe" if os.name == "nt" else "k6")
            if file.resolve() == file and file.is_file():
                with file.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() == pins[version]:
                        return str(file)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ValueError("Managed k6 engine missing, inactive or unverified")


class K6Runner:
    def __init__(self, binary: str | None = None) -> None:
        self.binary: str = binary or os.getenv("K6_BIN") or selected_binary()

    def run(
        self,
        context: DriverContext,
        scenario: PerformanceScenario,
        script: str,
    ) -> K6RunResult:
        script_path = context.workdir / "scenario.js"
        summary_path = context.workdir / "summary.json"
        points_path = context.workdir / "points.json"
        stdout_path = context.workdir / "k6.stdout.log"
        stderr_path = context.workdir / "k6.stderr.log"
        script_path.write_text(script, encoding="utf-8")

        env = os.environ.copy()
        env["TARGET_URL"] = str(scenario.target_url)

        timed_out = False
        cancelled = False
        generator_cpu_max: float | None = None
        cpu_sustained_current_seconds = 0.0
        cpu_sustained_max_seconds: float | None = None
        last_cpu_sample_at = time.monotonic()
        measurement_start = scenario.measurement.start_after_seconds
        measurement_end = measurement_start + scenario.steady_state_seconds

        with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open(
            "w", encoding="utf-8"
        ) as stderr:
            process_started_at = time.monotonic()
            process = subprocess.Popen(
                [
                    self.binary,
                    "run",
                    "--summary-export",
                    str(summary_path),
                    "--out",
                    f"json={points_path}",
                    str(script_path),
                ],
                stdout=stdout,
                stderr=stderr,
                env=env,
            )
            while process.poll() is None:
                if context.cancel_event.is_set():
                    cancelled = True
                    process.terminate()
                    break
                if time.time() >= context.deadline.timestamp():
                    timed_out = True
                    process.terminate()
                    break
                sampled_at = time.monotonic()
                elapsed_seconds = sampled_at - process_started_at
                sample_seconds = sampled_at - last_cpu_sample_at
                last_cpu_sample_at = sampled_at
                if measurement_start <= elapsed_seconds < measurement_end:
                    cpu = psutil.cpu_percent(interval=None) / 100.0
                    generator_cpu_max = max(generator_cpu_max or 0.0, cpu)
                    if cpu > scenario.validity.generator_cpu_max:
                        cpu_sustained_current_seconds += sample_seconds
                    else:
                        cpu_sustained_current_seconds = 0.0
                    cpu_sustained_max_seconds = max(
                        cpu_sustained_max_seconds or 0.0, cpu_sustained_current_seconds
                    )
                time.sleep(0.05)

            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

        return K6RunResult(
            summary_path=summary_path,
            points_path=points_path,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            returncode=process.returncode if process.returncode is not None else -1,
            generator_cpu_max=generator_cpu_max,
            generator_cpu_sustained_max_seconds=cpu_sustained_max_seconds,
            timed_out=timed_out,
            cancelled=cancelled,
        )
