import asyncio
import json
import shutil
import sqlite3
import tomllib
from contextlib import closing
from pathlib import Path
from threading import Barrier

import pytest
from testos_cli import agent_kit, state_check
from testos_cli.local_retest import read
from testos_cli.main import app
from testos_cli.project_scan import fingerprint
from typer.testing import CliRunner

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "data-checks"


def cli(*args, expected=0):
    r = CliRunner().invoke(app, list(map(str, args)))
    assert r.exit_code == expected, (r.output, r.exception)
    if r.stdout.lstrip().startswith("{"):
        return json.loads(r.stdout)


def check(plan, folder, *extra, expected=0):
    args = ["state-check", plan, folder, *extra]
    digest = cli(*args)["digest"]
    return cli(*args, "--approve", digest, expected=expected)


@pytest.fixture
def case(tmp_path):
    ref = tmp_path / "reference"
    ref.mkdir()
    (ref / "secret.txt").write_text("private-marker")
    with closing(sqlite3.connect(ref / "db")) as db:
        db.executescript("""
            CREATE TABLE totals(id INTEGER PRIMARY KEY, balance INTEGER);
            CREATE TABLE log(op INTEGER PRIMARY KEY, parent INTEGER REFERENCES totals(id));
            INSERT INTO totals VALUES (1, 2), (2, 0);
            INSERT INTO log VALUES (0, 1), (1, 1);
        """)
    shutil.copytree(ref, tmp_path / "candidate")
    plan = tmp_path / "test.json"
    plan.write_text(
        json.dumps(
            dict(
                format="state-check/1",
                reference="reference",
                candidate="candidate",
                database="db",
                keys=dict(totals=["id"], log=["op"]),
            )
        )
    )
    return plan


def test_database_same_total_foreign_keys_tree_changes_and_retest(case, tmp_path):
    root = tmp_path / "candidate"
    with closing(sqlite3.connect(root / "db")) as db:
        db.executescript("UPDATE totals SET balance=1; UPDATE log SET parent=3 WHERE op=1;")
    (root / "secret.txt").write_text("changed")
    (root / "more").mkdir()
    (tmp_path / "reference" / "missing").touch()
    folder = tmp_path / "failure"
    report = check(case, folder, expected=1)
    db = report["facts"]["database"]
    assert db["foreign_key_violations"] == 1
    assert db["tables"]["totals"]["changed"] == 2
    diff = report["facts"]["files"]
    assert diff["added"] == ["more/"] and diff["removed"] == ["missing"]
    assert diff["changed"] == ["secret.txt"] and "private-marker" not in json.dumps(report)
    assert cli("state-result", folder, report["digest"])["gate"] == "BLOCK"
    (root / "more").rmdir()
    shutil.copytree(tmp_path / "reference", root, dirs_exist_ok=True)
    extra = ["--previous", folder, "--previous-sha", report["digest"]]
    retry = check(case, tmp_path / "retry", *extra)
    assert retry["gate"] == "PASS"
    (tmp_path / "reference" / "missing").write_text("new")
    cli("state-check", case, tmp_path / "other", *extra, expected=2)
    (folder / "receipt.json").write_text("{}")
    cli("state-result", folder, report["digest"], expected=2)


@pytest.mark.parametrize("fault", ["wal", "duplicate", "missing", "bad_db", "schema"])
def test_no_false_pass(case, tmp_path, fault):
    path = tmp_path / "candidate" / "db"
    if fault == "wal":
        path.with_name("db-wal").touch()
    elif fault == "duplicate":
        config = read(case)
        config["keys"]["log"] = ["parent"]
        case.write_text(json.dumps(config))
    elif fault == "missing":
        path.rename(path.with_name("different"))
    elif fault == "bad_db":
        path.write_bytes(b"not SQLite")
    else:
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE UNIQUE INDEX uq ON log(op)")
    result = check(case, tmp_path / "result", expected=1 if fault == "schema" else 2)
    assert result["gate"] == ("BLOCK" if fault == "schema" else "INCONCLUSIVE")


def test_isolation_and_approval(case, tmp_path):
    root = tmp_path / "candidate"
    args = ["state-check", case, tmp_path / "result"]
    pin = cli(*args)["digest"]
    (root / "file").touch()
    cli(*args, "--approve", pin, expected=2)
    assert not (tmp_path / "result").exists()
    cli("state-check", case, root / "result", expected=2)
    (root / "file2").hardlink_to(root / "file")
    cli(*args, expected=2)


@pytest.mark.parametrize("lost_update", [True, False])
def test_overlapping_sqlite_writes(case, tmp_path, lost_update):
    cfg = read(case)
    cfg["workers"] = 2
    case.write_text(json.dumps(cfg))
    actual = tmp_path / "candidate"
    with closing(sqlite3.connect(actual / "db")) as db:
        db.executescript("DELETE FROM log; UPDATE totals SET balance=0;")
    start = Barrier(2, timeout=10)

    def operation(index):
        with closing(sqlite3.connect(actual / "db", timeout=10)) as db:
            old = db.execute("SELECT balance FROM totals WHERE id=1").fetchone()[0]
            start.wait()
            if lost_update:
                db.execute("UPDATE totals SET balance=? WHERE id=1", (old + 1,))
            else:
                db.execute("UPDATE totals SET balance=balance+1 WHERE id=1")
            db.execute("INSERT INTO log VALUES (?, 1)", (index,))
            db.commit()

    trace = tmp_path / "batch.json"
    state_check.record_batch(actual, 2, operation, trace)
    report = check(case, tmp_path / "result", expected=int(lost_update))
    facts = report["facts"]
    assert facts["batch"]["overlap_ns"] > 0
    assert facts["database"]["tables"]["log"]["expected"] == 2
    assert facts["database"]["tables"]["totals"]["changed"] == int(lost_update)
    events = read(trace)
    events["runs"][0].update(start=1, end=2)
    trace.write_text(json.dumps(events))
    assert check(case, tmp_path / "sequential", expected=2)["gate"] == "INCONCLUSIVE"
    (actual / "unrelated").touch()
    assert check(case, tmp_path / "stale", expected=2)["gate"] == "INCONCLUSIVE"


def kit(plan, folder, *options):
    args = ["agent-kit", plan, folder, *options]
    preview = cli(*args)
    assert not folder.exists()
    cli(*args, "--approve", preview["approval_digest"])
    return agent_kit.Session(folder, fingerprint(read(folder / "grant.json")))


def test_kit_changed_after_approval_and_audit(case, tmp_path):
    folder = tmp_path / "session"
    runner = kit(case, folder)
    assert runner.inspect()["state"] == "AVAILABLE"
    (tmp_path / "candidate" / "secret.txt").write_text("changed")
    assert runner.run()["gate"] == "INCONCLUSIVE"
    assert runner.run()["state"] == "FAILED"
    assert not (folder / "result").exists()
    assert (folder / "claimed.json").exists()


def test_session_retest_pins_previous_state_and_redacts_local_names(case, tmp_path):
    output = tmp_path / "candidate" / "personal.txt"
    output.touch()
    before = kit(case, tmp_path / "one").run()
    assert before["gate"] == "BLOCK" and before["files"]["added"] == 1
    assert "personal" not in json.dumps(before)
    output.rename(tmp_path / "unrelated")
    session = kit(
        case,
        tmp_path / "two",
        "--previous",
        tmp_path / "one" / "result",
        "--previous-sha",
        before["receipt"],
    )
    assert session.inspect()["previous"] == before["receipt"]
    assert session.run()["gate"] == "PASS"
    (tmp_path / "two" / "result" / "receipt.json").write_text("{}")
    with pytest.raises(ValueError):
        session.result()


def test_retest_shortcut_and_files_only(case, tmp_path):
    plan = read(case)
    del plan["keys"], plan["database"]
    case.write_text(json.dumps(plan))
    candidate = tmp_path / "candidate" / "secret.txt"
    candidate.write_text("malformed")
    original = tmp_path / "first"
    target = tmp_path / "next"
    session = kit(case, original)
    args = ["agent-retest", original, target]
    cli(*args, expected=2)
    fault = session.run()
    assert fault["gate"] == "BLOCK" and fault["files"]["changed"] == 1
    preview = cli(*args)
    candidate.write_text("private-marker")
    cli(*args, "--approve", preview["approval_digest"], expected=2)
    preview = cli(*args)
    assert preview["verification"]["parent"] == fault["receipt"]
    cli(*args, "--approve", preview["approval_digest"])
    retry = agent_kit.Session(target, fingerprint(read(target / "grant.json")))
    assert retry.run()["gate"] == "PASS"
    assert session.result() == fault
    (original / "claimed.json").write_text("{}")
    cli("agent-retest", original, tmp_path / "invalid", expected=2)


def test_client_profiles_and_reconnect(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    folder = tmp_path / "team space"
    kit(EXAMPLES / "export.json", folder)
    codex = tomllib.loads((folder / "codex.toml").read_text(encoding="utf8"))["mcp_servers"]
    workbuddy = read(folder / "workbuddy.json")["mcpServers"]
    openclaw = read(folder / "openclaw.json")["mcp"]["servers"]
    assert codex == workbuddy == openclaw

    async def visit(profile, first):
        params = StdioServerParameters(**profile["testos"])
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert {t.name for t in (await client.list_tools()).tools} == {
                "inspect_test",
                "run_test",
                "test_result",
            }

            async def call(name):
                response = await client.call_tool(name, {})
                assert not response.isError
                return json.loads(response.content[0].text)

            if first:
                bad = await client.call_tool("run_test", {"command": "unapproved"})
                assert bad.isError and not (folder / "claimed.json").exists()
                assert (await call("inspect_test"))["state"] == "AVAILABLE"
            original = await call("run_test")
            assert original["state"] == "COMPLETED"
            assert original["gate"] == "BLOCK"
            assert original["difference"]["changed"] == 2
            assert original == await call("test_result")
            return original

    first = asyncio.run(visit(codex, True))
    assert first == asyncio.run(visit(workbuddy, False))
    assert first == asyncio.run(visit(openclaw, False))
    assert len(list(folder.glob("????????????????????????????????.json"))) == 1
