import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from testos_cli import local_fixture as fixture
from testos_cli import local_verification as local
from testos_cli.main import app
from typer.testing import CliRunner


def write(path, stmt):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(stmt)


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "evidence"))
    seed = tmp_path / "baseline.sqlite"
    write(seed, "CREATE TABLE data (n INTEGER); INSERT INTO data VALUES (1),(2);")
    original = seed.read_bytes()
    cli = CliRunner()
    args = ["fixture-copy", str(seed), "--project", str(tmp_path)]
    approve = json.loads(cli.invoke(app, args).output)["digest"]
    assert not (tmp_path / "evidence").exists()
    result = cli.invoke(app, [*args, "--approve", approve])
    assert result.exit_code == 0, result.output
    created = json.loads(result.output)
    managed = fixture.Fixture(tmp_path, created["fixture"])
    assert managed.work == Path(created["application_database"])
    yield managed
    assert seed.read_bytes() == original


def test_recovery_and_lock(case, tmp_path):
    with case.exclusive():
        case.begin("1" * 32)
        write(case.work, "UPDATE data SET n=3-n; CREATE TABLE other(n);")
        assert not case.matches()
        with pytest.raises(sqlite3.Error):
            case.recover("")
        assert case.restore() == "RESTORED"
        assert case.matches()
        case.begin("2" * 32)
        assert case.restore() == "UNCHANGED"
        assert not case.pending.exists()

    with closing(sqlite3.connect(case.work)) as db:
        assert db.execute("SELECT * FROM data ORDER BY rowid").fetchall() == [(1,), (2,)]
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='other'").fetchone()


def test_interrupted_recovery_requires_fresh_approval(case, tmp_path):
    with case.exclusive():
        case.begin("a" * 32)
        write(case.work, "DELETE FROM data;")
    with pytest.raises(ValueError):
        case.begin("b" * 32)
    cli = CliRunner()
    args = ["fixture-reset", case.binding["id"], "--project", str(tmp_path)]
    stale = json.loads(cli.invoke(app, args).output)["digest"]
    write(case.work, "INSERT INTO data VALUES(5);")
    assert cli.invoke(app, [*args, "--approve", stale]).exit_code == 2
    assert not case.matches()
    current = json.loads(cli.invoke(app, args).output)["digest"]
    assert current != stale
    out = cli.invoke(app, [*args, "--approve", current])
    assert out.exit_code == 0 and case.matches()
    assert cli.invoke(app, [*args, "--approve", current]).exit_code == 2


@pytest.mark.parametrize("mode", ["link", "seed", "identity", "wal"])
def test_reject_substitution(case, mode):
    if mode == "link":
        os.link(case.work, case.folder / "alias")
    if mode == "seed":
        write(case.seed, "INSERT INTO data VALUES (1);")
    if mode == "identity":
        case.work.rename(case.folder / "old")
        write(case.work, "CREATE TABLE data(n INTEGER);")
    if mode == "wal":
        write(case.work, "PRAGMA journal_mode=WAL;")
    with pytest.raises(ValueError):
        case.begin("a" * 32)
    assert not case.pending.exists()


def test_reject_seed_change(tmp_path):
    source = tmp_path / "source.sqlite"
    write(source, "CREATE TABLE data(n INTEGER);")
    pin = fixture.create(tmp_path, source, "")["digest"]
    write(source, "INSERT INTO data VALUES (2);")
    with pytest.raises(ValueError):
        fixture.create(tmp_path, source, pin)


@pytest.mark.parametrize("outcome", ["exception", "interrupt", "restore_error"])
def test_restore_after_error(case, tmp_path, monkeypatch, outcome):
    origin = "http://127.0.0.1:8444"
    plan = local.Verification.model_validate(
        dict(
            api=dict(origin=origin, steps=[dict(path="/list", expect=dict(count=2))]),
            ui=dict(
                origin=origin, pages=["/"], pixels=True, toggles=[dict(path="/", test_id="switch")]
            ),
            load=dict(path="/list", contains="ready", seconds=4),
            unchanged=dict(file="working.sqlite", table="data", rows=2, column="n", total=3),
        )
    )
    monkeypatch.setattr(local, "browser_pin", lambda: ({"sha": "fixture"}, "fixture"))
    monkeypatch.setattr(local.local_load, "run", lambda *args: {"digest": "fixture"})
    calls = []

    def disrupt(*a, **kw):
        calls.append(1)
        write(case.work, "UPDATE data SET n=0;")
        if outcome == "interrupt":
            raise KeyboardInterrupt
        raise OSError

    def broken_reset(*args):
        raise TimeoutError()

    monkeypatch.setattr(local.ui_tour, "execute", disrupt)
    key = case.binding["id"]
    pin = local.verify(tmp_path, plan, "", fixture=key)["digest"]
    if outcome == "restore_error":
        monkeypatch.setattr(fixture, "backup", broken_reset)
    res = local.verify(tmp_path, plan, pin, fixture=key)
    assert res["gate"] == "BLOCK"
    assert res["observations"][-1]["database"]["total"] == 0
    if outcome == "restore_error":
        assert case.pending.exists() and res["recovery"] == "FAILED"
        next_run = local.verify(tmp_path, plan, pin, fixture=key)
        assert set(next_run["steps"].values()) == {"NOT_RUN"}
        assert next_run["gate"] == "INCONCLUSIVE" and not case.matches()
    else:
        assert res["recovery"] == "RESTORED" and case.matches()
    assert calls == [1]


def test_process_exit_keeps_recovery_marker(case, tmp_path):
    """An abrupt exit does not get Python finally blocks or a graceful lock release."""
    program = """
import os
import sqlite3
import sys
from pathlib import Path
from testos_cli.local_fixture import Fixture
case = Fixture(Path(sys.argv[1]),sys.argv[2])
with case.exclusive():
    case.begin("f"*32)
    db=sqlite3.connect(case.work)
    db.execute("UPDATE data SET n=44")
    db.commit()
    os._exit(47)
"""
    key = case.binding["id"]
    child = subprocess.run(
        [sys.executable, "-I", "-B", "-c", program, str(tmp_path), key], timeout=30
    )
    assert child.returncode == 47
    reopened = fixture.Fixture(tmp_path, key)
    with reopened.exclusive(), pytest.raises(ValueError):
        reopened.begin("0" * 32)
    preview = reopened.recover("")
    assert preview["scope"]["interrupted_run"] == "f" * 32
    assert reopened.recover(preview["digest"])["status"] == "RESTORED"
    assert case.matches() and not case.pending.exists()
    with case.exclusive():
        case.begin("1" * 32)
        assert case.restore() == "UNCHANGED"
