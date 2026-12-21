import os
import sqlite3
from contextlib import closing

import pytest
from testos_cli.local_observer import Invariant, resources


def test_public_snapshot(tmp_path):
    path = tmp_path / "data.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            "CREATE TABLE data(n INTEGER); INSERT INTO data VALUES (3),(2); "
            "CREATE VIEW v AS SELECT * FROM data;"
        )
        spec = Invariant(file=path.name, table="data", rows=2, column="n", total=5)
        pin = spec.identity(tmp_path)
        original = path.read_bytes()
        assert spec.observe(tmp_path, pin)["matched"]
        assert path.read_bytes() == original
        db.executescript("UPDATE data SET n=0;")
        assert not spec.observe(tmp_path, pin)["matched"]
        assert Invariant(file=path.name, table="data", rows=2).observe(tmp_path, pin)["matched"]
        db.executescript("UPDATE data SET n=NULL;")
        with pytest.raises(ValueError):
            spec.observe(tmp_path, pin)
        for edit in ({"table": "v"}, {"table": "absent"}, {"column": "unknown"}):
            with pytest.raises(ValueError):
                spec.model_copy(update=edit).observe(tmp_path, pin)
        with pytest.raises(ValueError):
            spec.observe(tmp_path, {})
        db.execute("PRAGMA journal_mode=WAL")
        with pytest.raises(ValueError):
            spec.observe(tmp_path, pin)


@pytest.mark.parametrize(
    "options",
    [
        {"file": "../other.db"},
        {"file": "/data.db"},
        {"table": "a;drop"},
        {"table": "sqlite_master"},
        {"rows": -1},
        {"column": "id"},
        {"total": 5},
        {"sql": "SELECT 1"},
        {"file": "A.db:stream"},
    ],
)
def test_limits(options):
    with pytest.raises(ValueError):
        Invariant.model_validate(dict({"file": "data.db", "table": "data", "rows": 0}, **options))


def test_process_binding():
    obs = resources(os.getpid())
    assert obs["resident_bytes"] > 0 and obs["cpu_seconds"] >= 0
    with pytest.raises(ValueError):
        resources(os.getpid(), obs["created"] - 1)


def test_interrupted_recheck(tmp_path, monkeypatch):
    from testos_cli import local_verification as local

    monkeypatch.setenv("TESTOS_PROJECT_HOME", str(tmp_path / "artifacts"))
    path = tmp_path / "test.sqlite"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("CREATE TABLE data(n INTEGER);")
    origin = "http://127.0.0.1:8643"
    plan = local.Verification.model_validate(
        dict(
            api=dict(origin=origin, steps=[dict(path="/list", expect=dict(count=0))]),
            ui=dict(
                origin=origin, pages=["/"], pixels=True, toggles=[dict(path="/", test_id="panel")]
            ),
            load=dict(path="/list", contains="count", seconds=4),
            unchanged=dict(file=path.name, table="data", rows=0),
        )
    )
    monkeypatch.setattr(local, "browser_pin", lambda: ({"sha": "fixture"}, "fixture"))
    monkeypatch.setattr(local.local_load, "run", lambda *args: {"digest": "fixture"})

    def interrupt(*a, **kw):
        raise KeyboardInterrupt()

    monkeypatch.setattr(local.ui_tour, "execute", interrupt)
    digest = local.verify(tmp_path, plan, "")["digest"]
    result = local.verify(tmp_path, plan, digest)
    assert result["steps"] == {"ui": "INCONCLUSIVE", "api": "NOT_RUN", "load": "NOT_RUN"}
    assert result["observations"][-1]["stage"] == "final"
    assert result["gate"] == "INCONCLUSIVE" and "KeyboardInterrupt" in result["gaps"]

    def disrupt(*a, **kw):
        with closing(sqlite3.connect(path)) as db:
            db.executescript("INSERT INTO data VALUES(4);")
        raise KeyboardInterrupt()

    monkeypatch.setattr(local.ui_tour, "execute", disrupt)
    changed = local.verify(tmp_path, plan, digest)
    assert changed["gate"] == "BLOCK"
    assert "restore_fixture_before_retest" in changed["gaps"]


def test_missing_recovery_evidence():
    from testos_cli.local_verification import ui_complete
    from testos_gui.tour import Tour

    plan = Tour.model_validate(
        dict(
            origin="http://127.0.0.1:8331",
            pages=["/"],
            views=["mobile"],
            pixels=True,
            toggles=[dict(path="/", test_id="options")],
        )
    )
    check = dict(id=0, result="PASS", executed=True, opened=True, closed=True)
    node = dict(navigation="loaded", page=0, gaps=[], sha256="fixture", state=dict(checks=[check]))
    tour = dict(
        status="OBSERVED",
        findings=[],
        gaps=[],
        runs=[dict(profile="chromium-mobile-light", nodes=[node])],
    )
    assert ui_complete(plan, tour)
    check.pop("closed")
    assert not ui_complete(plan, tour)
    tour["runs"] = []
    assert not ui_complete(plan, tour)
