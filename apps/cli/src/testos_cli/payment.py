"""Reproducible single-item payment checks for explicitly trusted local adapters."""

import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

CASES = {
    "normal": [("A", "evt-1")],
    "retry": [("A", "evt-1"), ("A", "evt-1")],
    "redelivery": [("A", "evt-1"), ("A", "evt-2")],
    "interleaved": [("A", "evt-1"), ("B", "evt-2"), ("A", "evt-3")],
}
DRIVER = "payment-sqlite/v1"
RULE = "支付成功后，每个订单只扣一次库存并且只发货一次，重复回调不得重复处理。"
Record = dict[str, Any]


def checksum(path: Path) -> str:
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("需要可信项目中的 payment.py，不能是符号链接。")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def observe(db: Path) -> tuple[int, list[str]]:
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as con:
        con.execute("PRAGMA trusted_schema=OFF")
        (stock,) = con.execute("select units from inventory").fetchmany(2)
        shipped = [r[0] for r in con.execute("select order_id from shipments limit 10")]
        if type(stock[0]) is not int or not set(shipped) <= {"A", "B"}:
            raise ValueError("Invalid ledger")
        return stock[0], sorted(shipped)


def exercise(source: Path, case: str) -> Record:
    steps: list[Record] = []
    orders: set[str] = set()
    with tempfile.TemporaryDirectory(prefix="testos-payment-") as folder:
        db = Path(folder).resolve() / "audit.db"
        with sqlite3.connect(db) as con:
            con.executescript(
                "CREATE TABLE inventory(units INTEGER NOT NULL); INSERT INTO inventory VALUES(10);"
                "CREATE TABLE shipments(order_id TEXT NOT NULL);"
            )
        con.close()
        for order, event in CASES[case]:
            orders.add(order)
            proc = subprocess.run(
                [sys.executable, "-I", str(source), str(db), order, event],
                cwd=folder,
                timeout=8,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k.upper()
                    in {"SYSTEMROOT", "PATH", "TEMP", "TMP", "TMPDIR", "LANG", "WINDIR"}
                },
            )
            if proc.returncode:
                return {
                    "case": case,
                    "steps": steps,
                    "gate": "INCONCLUSIVE",
                    "gap": "adapter error",
                }
            units, shipped = observe(db)
            expected = 10 - len(orders)
            status = proc.stdout.strip()
            if status not in (b"200", b"409", b"500"):
                raise ValueError("Missing adapter status")
            issues = []
            if units != expected:
                issues.append("inventory")
            if shipped != sorted(orders):
                issues.append("shipments")
            if status != b"200":
                issues.append("ack")
            steps.append(
                dict(
                    order=order,
                    event=event,
                    status=int(status),
                    stock=units,
                    expected_stock=expected,
                    shipments=shipped,
                    expected_shipments=sorted(orders),
                    issues=issues,
                )
            )
    return {
        "case": case,
        "steps": steps,
        "gate": "BLOCK" if any(s["issues"] for s in steps) else "PASS",
    }


def replay(source: Path) -> Record:
    before = checksum(source)
    results = []
    for case in CASES:
        try:
            results.append(exercise(source, case))
        except (ValueError, OSError, sqlite3.Error, subprocess.TimeoutExpired):
            results.append(
                {"case": case, "gate": "INCONCLUSIVE", "steps": [], "gap": "missing evidence"}
            )
    states = {r["gate"] for r in results}
    gate = "BLOCK" if "BLOCK" in states else "INCONCLUSIVE" if "INCONCLUSIVE" in states else "PASS"
    if checksum(source) != before:
        gate = "INCONCLUSIVE"
    return {"driver": DRIVER, "source_sha256": before, "gate": gate, "cases": results}
