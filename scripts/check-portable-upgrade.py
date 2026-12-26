"""Read the same synthetic failure across two trusted, unpacked TestOS releases."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

# Both versions must read the same connection. Only the original may consume the grant.
PROBE = """
import json, sys
from pathlib import Path
from testos_cli.connection import operator

client = operator(Path(sys.argv[1]))
client.inspect()
result = client.run() if sys.argv[2] == "run" else client.result()
print(json.dumps({"gate": result["gate"], "receipt": result["receipt"]}))
"""


def inventory(link: Path) -> dict[str, str]:
    files = {}
    for path in link.rglob("*"):
        if path.resolve() != path:
            raise ValueError("Unexpected link in connection")
        if path.is_file():
            files[path.relative_to(link).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def check(previous: Path, candidate: Path, output: Path) -> None:
    versions = [
        (root / "version.txt").read_text(encoding="ascii").strip() for root in (previous, candidate)
    ]
    if versions[0] == versions[1]:
        raise ValueError("Use different builds")
    output.mkdir(mode=0o700)
    link = output / "origin"
    env = dict(os.environ, TESTOS_PROJECT_HOME=str(output / "home"), PYTHONUTF8="1")

    def invoke(root: Path, *args: str) -> dict[str, Any]:
        proc = subprocess.run(
            [root / "runtime/python.exe", "-I", "-B", *args],
            env=env,
            cwd=output,
            capture_output=True,
            encoding="utf-8",
            timeout=90,
            check=True,
        )
        return json.loads(proc.stdout)

    def original(action: str, *params: str) -> dict[str, Any]:
        return invoke(previous, "-m", "testos_cli.main", action, "--connection", str(link), *params)

    original("setup")
    if not (link / "sample" / "expected.csv").is_file():
        raise ValueError("Expected the disposable CSV demonstration")
    preview = original("approve")
    original("approve", "--approve", preview["approval_digest"])
    first = invoke(previous, "-c", PROBE, str(link), "run")
    if first["gate"] != "BLOCK" or not first["receipt"]:
        raise ValueError("Expected a verifiable original failure")
    before = inventory(link)
    if not {"codex.toml", "workbuddy.json", "openclaw.json", "connection.json"} <= before.keys():
        raise ValueError("Missing client profiles")
    for version, root in [
        (versions[1], candidate),
        (versions[0], previous),
        (versions[1], candidate),
    ]:
        if invoke(root, "-c", PROBE, str(link), "read") != first or inventory(link) != before:
            raise ValueError("Original evidence or client data changed")
        print(json.dumps(dict(version=version, unchanged=len(before), **first)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--previous", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True, help="New directory for local evidence")
    opts = p.parse_args()
    check(
        opts.previous.resolve(strict=True),
        opts.candidate.resolve(strict=True),
        opts.output.absolute(),
    )
