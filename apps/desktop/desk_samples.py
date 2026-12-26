"""Developer-only sample projects. Never included in a customer build."""

import json
from pathlib import Path


def create(out: Path, *, comparison: bool = False) -> None:
    out.mkdir(parents=True, exist_ok=True)
    probe = out / "mutation-example"
    probe.mkdir()
    (probe / "README.md").write_text(
        "A reading must exceed threshold 10 to trigger.\n", encoding="utf8"
    )
    (probe / "sensor.py").write_text(
        "def trigger(value):\n    return value > 10\n", encoding="utf8"
    )
    (probe / "test_sensor.py").write_text(
        "from sensor import trigger\n\ndef test_range():\n    assert trigger(11)\n"
        "    assert not trigger(9)\n",
        encoding="utf8",
    )
    trial = out / "project-example"
    trial.mkdir()
    for filename, body in {
        "README.md": (
            "A paid order must reserve stock only once, even after a retry with a new event ID.\n"
        ),
        "inventory.py": """def reserve(stock, seen, order, event):
    if event not in seen:
        seen.add(event)
        return stock - 1
    return stock
""",
    "ledger.py": """import sqlite3

def reconcile(stock):
    db = sqlite3.connect(":memory:")
    try:
        db.execute("create table stock (quantity integer)")
        db.execute("insert into stock values (?)", (stock,))
        return db.execute("select quantity from stock").fetchone()[0]
    finally:
        db.close()
""",
    "orders.py": """from inventory import reserve
from ledger import reconcile

def remaining(messages):
    stock, seen = 10, set()
    for order, event in messages:
        stock = reserve(stock, seen, order, event)
    return reconcile(stock)
""",
    "test_normal.py": """from orders import remaining

def test_two_orders():
    assert remaining([('A','e1'),('B','e2')]) == 8
""",
    "test_retry.py": """from orders import remaining

def test_delivery_retry():
    assert remaining([('A','e1'),('B','e2'),('A','e3')]) == 8
""",
    }.items():
        (trial / filename).write_text(body, encoding="utf8")
    if comparison:
        from testos_cli.model_lab import fixture, implementation

        sample = out / "example"
        sample.mkdir()
        rule, variants, _ = fixture("refund")
        for name, data in {
            "rule": rule,
            "candidate": variants["late_dispatch"],
            "control": implementation("refund"),
        }.items():
            (sample / (name + ".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
