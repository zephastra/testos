"""Standalone reference order service. Only synthetic orders on a temporary loopback port."""

import json
import os
import re
import sqlite3
import sys
import threading
import time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MODE = sys.argv[1]
ROOT = Path.cwd()
LOCK = threading.Lock()
PG = os.getenv("TESTOS_LAB_PG")
CACHE = {}
REDIS = os.getenv("TESTOS_LAB_REDIS")
if REDIS:
    if os.getenv("TESTOS_LAB_REDIS_LIB"):
        sys.path.append(os.environ["TESTOS_LAB_REDIS_LIB"])
    import redis

    cache = redis.Redis(host="127.0.0.1", port=int(REDIS), decode_responses=True, socket_timeout=2)


def connect():
    if PG:
        import psycopg

        return psycopg.connect(PG)
    return sqlite3.connect("shop.db")


def sql(db, query, *params):
    return db.execute(query.replace("?", "%s") if PG else query, params)


def record(db, order, event):
    sql(db, "insert into events values (?, ?, ?)", order, time.time_ns(), event)


def fulfill(db, order):
    row = sql(db, "select state from orders where id=?", order).fetchone()
    if MODE == "fixed" and row[0] == "cancelled":
        record(db, order, "ignored")
        return
    sql(db, "update product set stock=stock-1")
    sql(db, "insert into movements values (?, -1)", order)
    sql(db, "insert into ledger values (?, 9900)", order)
    record(db, order, "fulfilled")


def transact(db, order, action):
    if action == "buy":
        sql(db, "insert into orders values (?, 'paid')", order)
        sql(db, "insert into payments values (?, 9900)", order)
        record(db, order, "paid")
        if MODE == "baseline":
            fulfill(db, order)
        else:
            sql(db, "insert into pending values (?)", order)
            record(db, order, "queued")
    elif action == "cancel":
        if sql(
            db, "update orders set state='cancelled' where id=? and state='paid'", order
        ).rowcount:
            sql(db, "insert into payments values (?, -9900)", order)
            record(db, order, "refunded")
            if sql(db, "select 1 from movements where id=?", order).fetchone():
                sql(db, "update product set stock=stock+1")
                sql(db, "insert into movements values (?, 1)", order)
                sql(db, "insert into ledger values (?, -9900)", order)
                record(db, order, "reversed")
    elif action == "deliver":
        if sql(db, "delete from pending where id=?", order).rowcount:
            record(db, order, "delivered")
            fulfill(db, order)
        else:
            record(db, order, "empty")
    return sql(db, "select state from orders where id=?", order).fetchone()[0]


class Handler(BaseHTTPRequestHandler):
    # Replies are length-delimited. Keep the local browser connection open between actions.
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json"):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.reply(
                """<!doctype html><title>Reference Store</title>
            <h1>One sensor · CNY 99</h1><button onclick="submitOrder('buy')">Pay</button>
            <button onclick="submitOrder('cancel')">Cancel</button>
            <output>new</output><script>async function submitOrder(action) {
                const res=await fetch('/'+action+'/WEB-01',{method:'POST'});
                document.querySelector('output').textContent=(await res.json()).state
            }</script>""",
                "text/html; charset=utf-8",
            )
        elif re.fullmatch("/status/[A-Z0-9-]{1,30}", self.path):
            key = ROOT.name + ":" + self.path.split("/")[-1]
            self.reply(json.dumps({"state": cache.get(key) if REDIS else CACHE.get(key)}))
        else:
            self.send_error(404)

    def do_POST(self):
        match = re.fullmatch("/(buy|cancel|deliver)/([A-Z0-9-]{1,30})", self.path)
        if not match:
            self.send_error(404)
            return
        action, order = match.groups()
        with LOCK, closing(connect()) as db:
            state = transact(db, order, action)
            db.commit()
            key = ROOT.name + ":" + order
            if REDIS:
                cache.set(key, state, ex=120)
            else:
                CACHE[key] = state
        self.reply(json.dumps({"id": order, "state": state}))


with closing(connect()) as db:
    for statement in [
        "create table product(stock int)",
        "insert into product values(100)",
        "create table orders(id text primary key,state text)",
        "create table pending(id text primary key)",
        "create table payments(id text, cents int)",
        "create table ledger(id text, cents int)",
        "create table movements(id text, units int)",
        "create table events(id text, stamp bigint, event text)",
    ]:
        db.execute(statement)
    db.commit()

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
Path("port").write_text(str(server.server_port))
server.serve_forever()
