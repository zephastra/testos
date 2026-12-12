"""Single-item payment callback adapter for the TestOS SQLite exercise."""

import sqlite3
import sys

db, order, event = sys.argv[1:]
with sqlite3.connect(db) as ledger:
    ledger.execute("BEGIN IMMEDIATE")
    ledger.execute("CREATE TABLE IF NOT EXISTS handled (key TEXT PRIMARY KEY)")
    key = event
    if ledger.execute("INSERT OR IGNORE INTO handled VALUES (?)", (key,)).rowcount:
        ledger.execute("UPDATE inventory SET units = units - 1")
        ledger.execute("INSERT INTO shipments VALUES (?)", (order,))
print(200)
