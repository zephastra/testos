"""Run the included React and Vue clients offline, with a common oracle and SQLite seed."""

import json
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from testos_cli.form_check import read_result
from testos_cli.local_fixture import Fixture
from testos_cli.main import app
from typer.testing import CliRunner

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "testing/form_example"


def main(project: Path, vue: Path, *, journey: bool = False) -> None:
    project.mkdir()
    cli = CliRunner()
    bundles = project / "bundles"
    subprocess.run(
        ["node", str(HERE / "build-form-clients.cjs"), str(bundles), str(vue)], check=True
    )

    def call(args, rc=0):
        res = cli.invoke(app, [*args, "--project", str(project)])
        assert res.exit_code == rc, (res.exception, res.output)
        return json.loads(res.output)

    seed = project / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript(
            "CREATE TABLE samples(id INTEGER PRIMARY KEY, score INTEGER);"
            "INSERT INTO samples VALUES(1,2),(2,3);"
        )
    initial = seed.read_bytes()
    copy = ["fixture-copy", str(seed)]
    key = call(copy + ["--approve", call(copy)["digest"]])["fixture"]
    fixture = Fixture(project, key)
    adapter = project / "app.py"
    shutil.copyfile(EXAMPLE / "client_app.py", adapter)
    rows = []
    for framework in ("react", "vue"):
        client = project / f"{framework}.js"
        parent = []
        trials = [
            (case, version) for case in ("wrong", "repeat", "stale") for version in (case, "fixed")
        ]
        for case, fault in trials:
            start = time.monotonic()
            shutil.copyfile(bundles / f"{framework}-{fault}.js", client)
            cmd = [
                "form-check",
                str(EXAMPLE / ("journey.json" if journey else "plan.json")),
                "--adapter",
                str(adapter),
                "--fixture",
                key,
                "--client-script",
                str(client),
            ]
            if fault == "fixed":
                assert parent
                cmd.extend(parent)
            preview = call(cmd)
            run = call(cmd + ["--approve", preview["approve"]], 0 if fault == "fixed" else 1)
            read = call(
                ["form-result", run["id"], "--sha", run["sha"]], 0 if fault == "fixed" else 1
            )
            assert read["result"] == run["result"]
            result = read["result"]
            if fault != "fixed":
                parent = ["--original", read["id"], "--original-sha", read["sha"]]
            if fault == "wrong":
                assert result["request"] == "MISMATCH"
            if fault == "repeat":
                assert result["request"] == "REPEATED" and result["attempts"] == 2
            if fault in ("wrong", "repeat"):
                assert result["business"] == "NOT_RUN" and "posts" not in run["evidence"]
                assert read["recovery"] == "UNCHANGED"
            else:
                assert result["request"] == "MATCH" and run["evidence"]["posts"] == 1
                assert read["recovery"] == "RESTORED"
            if fault == "stale":
                assert [k for k, v in result["checks"].items() if v != "PASS"] == ["after.ui"]
            if fault == "fixed":
                assert run["original"]["id"] == parent[1]
                source = read_result(project, parent[1], parent[3])
                assert run["client_sha"] != source["client_sha"]
                assert run["adapter_sha"] == source["adapter_sha"]
                assert run["scope"] == source["scope"]
                assert result["gate"] == "PASS" and result["attempts"] == 1
            assert result["release"] == "UNDECIDED"
            assert (
                seed.read_bytes() == initial and fixture.matches() and not fixture.pending.exists()
            )
            rows.append(
                dict(
                    framework=framework,
                    case=case,
                    fault=fault,
                    seconds=round(time.monotonic() - start, 2),
                    original=run["original"],
                    **read,
                )
            )
            (project / "index.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
            print(framework, fault, result["request"], result["gate"], read["recovery"], flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    main(
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]).resolve(strict=True),
        journey=sys.argv[3:] == ["--journey"],
    )
