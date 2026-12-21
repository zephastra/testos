"""One local CLI pilot. Only creates fixtures in a new directory; no server or external API."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from testos_cli.local_fixture import Fixture
from testos_cli.main import app
from typer.testing import CliRunner

SAMPLES = Path(__file__).resolve().parents[1] / "testing/form_example"


def main(project: Path, *, journey: bool = False) -> None:
    project.mkdir()
    cli = CliRunner()

    def invoke(args, code=0):
        out = cli.invoke(app, [*args, "--project", str(project)])
        assert out.exit_code == code, (out.exception, out.output)
        return json.loads(out.output)

    seed = project / "seed.sqlite"
    with closing(sqlite3.connect(seed)) as db:
        db.executescript(
            "CREATE TABLE samples(id INTEGER PRIMARY KEY, score INTEGER);"
            "INSERT INTO samples VALUES(1,2),(2,3);"
        )
    payload = seed.read_bytes()
    copy = ["fixture-copy", str(seed)]
    key = invoke(copy + ["--approve", invoke(copy)["digest"]])["fixture"]
    fixture = Fixture(project, key)
    assert fixture.matches()
    source = (SAMPLES / "app.py").read_text(encoding="utf8")
    adapter = project / "app.py"
    results = []
    plan_path = SAMPLES / "plan.json"
    if journey:
        spec = json.loads((SAMPLES / "journey.json").read_bytes())
        spec["fields"]["note"] = "case-text"
        # Independently pinned expected text for specimen example_v1, record 3, field note.
        source = source.replace('"TestOSSample"', '"samplee53faba43e"')
        plan_path = project / "journey.json"
        plan_path.write_text(json.dumps(spec, indent=2))
    trials = (
        (
            ("old_view", 1),
            ("swap", 1),
            ("lost_view", 2),
            ("ambiguous", 2),
            ("wrong_link", 2),
            ("dirty_get", 2),
            ("none", 0),
        )
        if journey
        else (
            ("false_success", 1),
            ("swap", 1),
            ("stale_ui", 1),
            ("stale_api", 1),
            ("duplicate", 1),
            ("missing", 2),
            ("lost_response", 2),
            ("dirty_get", 2),
            ("extra_input", 2),
            ("redirect", 2),
            ("none", 0),
        )
    )
    for fault, code in trials:
        adapter.write_text(source.replace('FAULT = "none"', f'FAULT = "{fault}"'), encoding="utf8")
        args = [
            "form-check",
            str(plan_path),
            "--adapter",
            str(adapter),
            "--fixture",
            key,
        ]
        if fault == "none":
            args.extend(["--original", results[0]["id"], "--original-sha", results[0]["sha"]])
        preview = invoke(args)
        assert preview["status"] == "PREVIEW" and fixture.matches()
        run = invoke(args + ["--approve", preview["approve"]], code)
        assert seed.read_bytes() == payload and fixture.matches() and not fixture.pending.exists()
        proof = invoke(["form-result", run["id"], "--sha", run["sha"]], code)
        assert proof["result"] == run["result"]
        if fault in ("extra_input", "redirect", "dirty_get", "wrong_link", "ambiguous"):
            assert "posts" not in run["evidence"] and proof["result"]["business"] == "NOT_RUN"
        else:
            assert run["evidence"]["posts"] == 1
        if fault == "old_view":
            assert [k for k, v in proof["result"]["checks"].items() if v != "PASS"] == [
                "after.result_page"
            ]
        if fault == "lost_view":
            assert proof["result"]["checks"]["after.result_page"] == "INCONCLUSIVE"
        result = dict(fault=fault, original=run["original"], **proof)
        results.append(result)
        print(fault, run["result"]["gate"], proof["recovery"], flush=True)
        (project / "index.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    assert results[1]["result"]["checks"]["after.total"] == "PASS"
    assert results[1]["result"]["checks"]["after.keyed_sha"] == "BLOCK"
    print("Original failure retained and verified after repair")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    main(Path(sys.argv[1]).resolve(), journey=sys.argv[2:] == ["--journey"])
