import sqlite3
from contextlib import closing

import pytest
from testos_cli.local_consistency import Match, compare
from testos_cli.local_observer import Invariant


@pytest.mark.parametrize(
    "obj", [{}, {"x": None}, {"x": [{"v": True}]}, {"x": [{"v": "2"}]}, {"x": [{}]}]
)
def test_incomplete_is_not_zero(obj):
    m = Match(step=1, path=["x"], operation="sum", field="v", database="total")
    assert compare([m], [m.extract(obj)], {"total": 0}) == ["INCONCLUSIVE"]
    assert compare([m], [m.extract({"x": []})], {"total": 0}) == ["PASS"]


def test_deny_sensitive_fields_and_expressions():
    for field in ("api_key", "token", "foo.bar", "password", "i;select"):
        with pytest.raises(ValueError):
            Match(step=1, path=[field], database="rows")


def test_ambiguous_keys(tmp_path):
    with closing(sqlite3.connect(tmp_path / "data.db")) as db:
        db.executescript(
            "CREATE TABLE items(k INTEGER,n INTEGER); INSERT INTO items VALUES (1,2),(1,3);"
        )
    invariant = Invariant(file="data.db", table="items", rows=2, column="n", total=5)
    pin = invariant.identity(tmp_path)
    assert invariant.observe(tmp_path, pin)["matched"]
    for key in ("k", "missing", "x;select"):
        with pytest.raises(ValueError):
            invariant.observe(tmp_path, pin, key=key)
