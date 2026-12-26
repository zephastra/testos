"""Exercise the installed TestOS CLI on a fresh, fixed offline world. Never use user plans."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from xml.etree import ElementTree


def check(folder: Path, python: Path) -> None:
    project = folder / "synthetic"
    project.mkdir()
    link = folder / "link"
    env = dict(os.environ, TESTOS_PROJECT_HOME=str(folder / "home"), PYTHONUTF8="1")

    def command(*args: str, expected: int = 0) -> str:
        result = subprocess.run(
            [str(python), "-I", "-B", "-m", "testos_cli.main", *args, "--connection", str(link)],
            cwd=folder,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=45,
        )
        if result.returncode != expected:
            raise RuntimeError(
                f"Unexpected exit {result.returncode} for {args[0]}: {result.stderr[-500:]}"
            )
        return result.stdout

    def cli(*args: str) -> Any:
        return json.loads(command(*args))

    def save(filename: str, value: Any) -> None:
        (project / filename).write_text(json.dumps(value), encoding="utf-8")

    def point(x: int, y: int) -> dict[str, int]:
        return {"x": x, "y": y}

    save(
        "reference.json",
        dict(
            frame="world-mm",
            start=point(0, 0),
            target=point(10, 0),
            ticks=2,
            tick_ms=1000,
            max_speed_mm_s=10,
            clearance_mm=1,
            obstacles=[point(5, 0)],
        ),
    )
    cli("setup", "--project", str(project))
    assert cli("plugins", "search", "robotics")[0]["id"] == "motion_trace"
    assert (
        cli("handoff", "--role", "planner", "--out", str(folder / "planner"))["next_role"]
        == "planner"
    )
    assert cli("trace-plan", "motion", "0")["status"] == "DRAFT"
    prior = None
    for attempt, (name, delta) in enumerate(
        [("BLOCK", [point(10, 0), point(0, 0)]), ("PASS", [point(5, 4), point(5, -4)])]
    ):
        save("trace.json", dict(frame="world-mm", tick_ms=1000, deltas=delta))
        action = "recheck" if attempt else "approve"
        preview = cli(action)
        plan = preview["verification"]
        assert plan["parent"] == prior and plan["criteria"]["plan"]["kind"] == "motion"
        cli(action, "--approve", preview["approval_digest"])
        assert (
            cli("handoff", "--role", "runner", "--out", str(folder / f"runner{attempt}"))[
                "next_role"
            ]
            == "runner"
        )
        run = ("ci-check", "--plan-pin", plan["digest"], "--junit")
        junit = command(*run, expected=0 if attempt else 1)
        xml = ElementTree.fromstring(junit)
        assert xml.attrib["errors"] == "0" and int(xml.attrib["failures"]) == 1 - attempt
        (folder / f"{name}.xml").write_text(junit, encoding="utf-8")
        report = cli("handoff")
        role = "reviewer" if attempt else "repair"
        assert report["gate"] == name and report["parent"] == prior and report["next_role"] == role
        prior = report["receipt"]
        assert xml.findtext(".//system-out") == "receipt=" + prior
        print(name, prior)
        assert ElementTree.fromstring(command(*run, expected=2)).attrib["errors"] == "1"
    history = cli("project-profile")["history"]
    assert history["verified"] == 2 and history["total_regressions"] == 1
    print("Verified one regression from a fresh approval and the original failure.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, help="A new private folder for synthetic evidence")
    p.add_argument(
        "--package", type=Path, help="Local Windows build to check instead of the installed CLI"
    )
    args = p.parse_args()
    python = (
        (args.package.resolve() / "runtime" / "python.exe")
        if args.package
        else Path(sys.executable)
    )
    if args.output:
        args.output.mkdir(mode=0o700)
        check(args.output.resolve(), python)
    else:
        with TemporaryDirectory() as folder:
            check(Path(folder).resolve(), python)


if __name__ == "__main__":
    main()
