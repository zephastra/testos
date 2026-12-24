"""Run a reviewed shell transform in a private, offline rootless Podman container."""

import base64
import hashlib
import os
import re
import shutil
import subprocess
import time
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .file_checks import LIMIT

Row = dict[str, Any]


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    script: str
    input: str
    image: str = Field(pattern=r"^[a-f0-9]{64}$")
    wsl: str | None = Field(default=None, pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,47}$")


# No executable text, arguments, paths or image tags come from response data.
# The trusted image must provide sh and standard BusyBox utilities.
SUPERVISOR = r"""
set -eu
cd /job
umask 077
IFS= read -r program
IFS= read -r sample
printf '%s' "$program" | base64 -d > program
printf '%s' "$sample" | base64 -d > input
unset sample program
rc=0
timeout -k 1 8 env -i PATH=/bin:/usr/bin HOME=/job /bin/sh program input output \
    </dev/null >/dev/null 2>&1 || rc=$?
printf 'job1 %d\n' "$rc"
find . -mindepth 1 -print0 | tr -cd '\000' | wc -c
for file in program input output; do
    if [ -f "$file" ] && [ ! -L "$file" ] && [ "$(stat -c %h "$file")" = 1 ]; then
        sha256sum "$file" | cut -d " " -f 1
    else
        echo absent
    fi
done
if [ -f output ] && [ ! -L output ] && [ "$(stat -c %s output)" -le 1048576 ]; then
    cat output
fi
"""


def digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def podman(job: Job) -> list[str]:
    if job.wsl:
        if os.name != "nt":
            raise ValueError("Use WSL only on Windows")
        binary = shutil.which("wsl.exe")
        if not binary:
            raise ValueError("Missing WSL")
        return [binary, "-d", job.wsl, "--exec", "podman", "--remote=false"]
    binary = shutil.which("podman")
    if not binary:
        raise ValueError("Missing Podman")
    return [binary, "--remote=false"]


def run_pod(
    cmd: list[str], *args: str, data: bytes = b"", seconds: int = 15
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [*cmd, *args],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=seconds,
        check=False,
    )


def parse_output(output: bytes, program: bytes, sample: bytes) -> tuple[Row, bytes | None]:
    banner, count, script_hash, input_hash, file_hash, data = output.split(b"\n", 5)
    if not banner.startswith(b"job1 ") or not count.strip().isdigit() or not banner[5:].isdigit():
        raise ValueError("Incomplete observer")
    code = int(banner[5:])
    if code > 255 or any(
        not re.fullmatch(rb"absent|[0-9a-f]{64}", h) for h in (script_hash, input_hash, file_hash)
    ):
        raise ValueError("Incomplete observer")
    observed = dict(
        exit=code,
        entries=int(count),
        script_unchanged=script_hash == digest(program).encode(),
        input_unchanged=input_hash == digest(sample).encode(),
        output_present=file_hash != b"absent",
    )
    if file_hash == b"absent":
        return observed, None
    if len(data) > LIMIT or file_hash != digest(data).encode():
        raise ValueError("Incomplete output")
    return observed, data


def execute(job: Job, program: bytes, sample: bytes) -> tuple[Row, bytes | None]:
    cmd = podman(job)
    rootless = run_pod(cmd, "info", "--format", "{{.Host.Security.Rootless}}")
    image = run_pod(cmd, "image", "inspect", "--format", "{{.Id}}", job.image)
    if (
        rootless.returncode
        or rootless.stdout.strip() != b"true"
        or image.returncode
        or (image.stdout.strip().removeprefix(b"sha256:") != job.image.encode())
    ):
        raise ValueError("Need an existing pinned image in a rootless store")
    name = "testos-file-" + uuid4().hex
    payload = base64.b64encode(program) + b"\n" + base64.b64encode(sample) + b"\n"
    result: Row = dict(cleanup="UNKNOWN")
    actual = None
    try:
        proc = run_pod(
            cmd,
            "run",
            "--name",
            name,
            "--rm",
            "-i",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--read-only-tmpfs=false",
            "--cap-drop=all",
            "--security-opt=no-new-privileges",
            "--pids-limit=24",
            "--memory=64m",
            "--user=65534:65534",
            "--http-proxy=false",
            "--image-volume=ignore",
            "--tmpfs",
            "/job:rw,noexec,nosuid,nodev,size=4m,mode=1777",
            "--timeout=18",
            "--entrypoint=/bin/sh",
            job.image,
            "-c",
            SUPERVISOR,
            data=payload,
            seconds=35,
        )
        if proc.returncode:
            result["error"] = "OBSERVER_UNAVAILABLE"
        else:
            observed, actual = parse_output(proc.stdout, program, sample)
            result.update(observed)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        result["error"] = "MISSING_OBSERVATION"
    finally:
        for _ in range(5):
            remaining = run_pod(cmd, "container", "exists", name)
            if remaining.returncode == 1:
                result["cleanup"] = "VERIFIED"
                break
            if remaining.returncode:
                break
            time.sleep(0.25)
    return result, actual
