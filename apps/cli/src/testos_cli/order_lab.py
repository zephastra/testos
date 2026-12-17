"""Reference ERP validation. Never sends traffic outside the local machine."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from .payment import checksum

Record = dict[str, Any]
DRIVER = "order-reconciliation/v1"
RULE = "订单取消并退款后，即使扣库存消息延迟或重投，库存也要恢复，净收款和销售账都必须为零。"
STAGES = ("baseline", "candidate", "fixed")
TOOLS = ("playwright", "http", "k6", "sql")
PLAN = {
    "rule": RULE,
    "drivers": list(TOOLS),
    "scope": "24 scripted orders + 1 browser order, 4 virtual users",
    "cases": ["paid", "cancel-before-delivery", "cancel-after-delivery", "redelivery"],
    "defect": "ERP-017",
    "initial_stock": 100,
    "price_cents": 9900,
    "expected_requests": 88,
}


@contextmanager
def database(directory: Path, env: dict[str, str]) -> Iterator[Any]:
    port = os.getenv("TESTOS_LAB_PG_PORT")
    if not port:
        with closing(sqlite3.connect(directory / "shop.db")) as db:
            yield db
        return
    import psycopg
    from psycopg import sql

    schema = "lab_" + uuid4().hex
    conn = psycopg.connect(
        host="127.0.0.1",
        port=int(port),
        user="testos",
        dbname="postgres",
        password=os.environ["TESTOS_LAB_PASSWORD"],
        autocommit=True,
    )
    with closing(conn):
        ident = sql.Identifier(schema)
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(ident))
        try:
            conn.execute(sql.SQL("SET search_path TO {}").format(ident))
            env["TESTOS_LAB_PG"] = psycopg.conninfo.make_conninfo(
                conn.info.dsn,
                password=os.environ["TESTOS_LAB_PASSWORD"],
                options="-csearch_path=" + schema,
            )
            yield conn
        finally:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(ident))


def browser_flow(base: str) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    local = Path(sys.prefix).parent / "work" / "browsers"
    if local.is_dir() and any(local.glob("chromium_headless_shell-*")):
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page()
            page.set_default_timeout(8000)
            page.goto(base)
            states = []
            for action, state in [("Pay", "paid"), ("Cancel", "cancelled")]:
                page.get_by_role("button", name=action).click()
                page.get_by_text(state, exact=True).wait_for()
                states.append(page.locator("output").inner_text())
            return {"order": "WEB-01", "states": states}
        finally:
            browser.close()


def inspect_ledger(db: Any, cache: dict[str, str]) -> Record:
    wanted = {
        "WEB-01": "cancelled",
        **{f"K-{i}": "paid" if i % 3 == 2 else "cancelled" for i in range(24)},
    }
    orders = dict(db.execute("select id,state from orders").fetchall())

    def grouped(table: str, field: str) -> dict[str, int]:
        return dict(db.execute(f"select id,sum({field}) from {table} group by id").fetchall())

    inventory = grouped("movements", "units")
    cash = grouped("payments", "cents")
    sales = grouped("ledger", "cents")
    affected = []
    for key, state in wanted.items():
        count = int(state == "paid")
        if (
            inventory.get(key, 0) != -count
            or cash.get(key, 0) != 9900 * count
            or sales.get(key, 0) != 9900 * count
        ):
            affected.append(key)
    stock = db.execute("select stock from product").fetchone()[0]
    pending = db.execute("select count(*) from pending").fetchone()[0]
    events = db.execute("select id,stamp,event from events order by stamp").fetchall()
    trace = [
        {"id": key, "ns": stamp, "event": event} for key, stamp, event in events if key == "WEB-01"
    ]
    expected = 100 - sum(s == "paid" for s in wanted.values())
    totals = {
        "stock": stock,
        "expected_stock": expected,
        "pending": pending,
        "cash": sum(cash.values()),
        "sales": sum(sales.values()),
        "difference": sum(sales.values()) - sum(cash.values()),
        "affected": affected,
        "orders": len(orders),
        "trace": trace,
        "states_match": orders == wanted and cache == wanted,
    }
    complete = (
        {"paid", "refunded"} <= {item["event"] for item in trace}
        and set(orders) == set(wanted) == set(cache)
        and set(cash) == set(wanted)
        and set(inventory) <= set(wanted)
        and set(sales) <= set(wanted)
        and pending == 0
    )
    totals["gate"] = (
        "INCONCLUSIVE"
        if not complete
        else "BLOCK"
        if affected or stock != expected or not totals["states_match"]
        else "PASS"
    )
    totals["evidence"] = [
        {
            "order": key,
            "state": orders.get(key),
            "cached": cache.get(key),
            "stock_delta": inventory.get(key, 0),
            "cash": cash.get(key),
            "sales": sales.get(key, 0),
            "events": [e for k, _, e in events if k == key],
        }
        for key in wanted
    ]
    return totals


@contextmanager
def lab_directory() -> Iterator[str]:
    directory = tempfile.TemporaryDirectory(prefix="testos-erp-")
    try:
        yield directory.name
    finally:
        # Windows can briefly retain handles after the child process exits.
        # Retry cleanup only, never repeat the business actions.
        for delay in (0, 0.05, 0.15, 0.4):
            if delay:
                time.sleep(delay)
            try:
                directory.cleanup()
                break
            except PermissionError:
                if sys.platform != "win32" or delay == 0.4:
                    raise


def run_one(folder: Path, stage: str) -> Record:
    if stage not in STAGES:
        raise ValueError("Unknown stage")
    binary = os.getenv("K6_BIN") or shutil.which("k6")
    if not binary and sys.platform == "win32":
        tools = Path(sys.prefix).parent / "work" / "tools" / "k6"
        if tools.is_dir():
            binary = next((str(path) for path in tools.glob("k6-*/k6.exe")), None)
    if not binary:
        raise ValueError("请先安装 k6 或指定 K6_BIN。")
    source = folder / "erp.py"
    script = folder / "load.js"
    fingerprint = [checksum(source), checksum(script)]
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "PATH",
            "TEMP",
            "TMP",
            "TMPDIR",
            "LANG",
            "WINDIR",
            "TESTOS_LAB_REDIS",
            "TESTOS_LAB_REDIS_LIB",
        }
    }
    env["K6_NO_USAGE_REPORT"] = "true"
    with lab_directory() as folder_name:
        work = Path(folder_name).resolve()
        with database(work, env) as db:
            service = subprocess.Popen(
                [sys.executable, "-I", str(source), stage],
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                for _ in range(200):
                    if service.poll() is not None:
                        raise ValueError("参考 ERP 启动失败，请核对本地依赖。")
                    if (work / "port").is_file() and (work / "port").read_text().isdigit():
                        break
                    time.sleep(0.05)
                port = int((work / "port").read_text())
                base = f"http://127.0.0.1:{port}"
                web = browser_flow(base)
                with httpx.Client(base_url=base, trust_env=False, timeout=5) as client:
                    codes = [client.post("/deliver/WEB-01").status_code for _ in range(2)]
                    proc = subprocess.run(
                        [binary, "run", "--quiet", "--env", f"LAB_PORT={port}", str(script)],
                        cwd=work,
                        timeout=60,
                        capture_output=True,
                        env={k: v for k, v in env.items() if not k.startswith("TESTOS_")},
                    )
                    stats = json.loads((work / "stats.json").read_text())
                    cache = {
                        key: client.get("/status/" + key).raise_for_status().json()["state"]
                        for key in ["WEB-01", *[f"K-{i}" for i in range(24)]]
                    }
                result = inspect_ledger(db, cache)
                result.update(
                    stage=stage,
                    web=web,
                    http=codes,
                    load=stats,
                    source=fingerprint,
                    database="PostgreSQL" if env.get("TESTOS_LAB_PG") else "SQLite",
                    cache="Redis" if env.get("TESTOS_LAB_REDIS") else "Memory",
                )
                if (
                    proc.returncode
                    or stats["iterations"] != 24
                    or stats["requests"] != 88
                    or stats["failed"]
                    or codes != [200, 200]
                    or [checksum(source), checksum(script)] != fingerprint
                ):
                    result["gate"] = "INCONCLUSIVE"
            finally:
                service.terminate()
                try:
                    service.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait()
                if env.get("TESTOS_LAB_REDIS"):
                    import redis

                    connection = redis.Redis(
                        host="127.0.0.1", port=int(env["TESTOS_LAB_REDIS"]), socket_timeout=3
                    )
                    keys = [
                        work.name + ":" + key for key in ["WEB-01", *[f"K-{i}" for i in range(24)]]
                    ]
                    connection.delete(*keys)
                    if connection.exists(*keys):
                        raise ValueError("缓存清理失败")
                    connection.close()
    result["cleaned"] = not work.exists()
    return result


def run_lab(folder: Path, fixed: bool = False) -> Record:
    runs = []
    for stage in ("baseline", "fixed" if fixed else "candidate"):
        try:
            runs.append(run_one(folder, stage))
        except Exception as exc:
            return {
                "driver": DRIVER,
                "gate": "INCONCLUSIVE",
                "runs": runs,
                "gap": f"{stage} · {type(exc).__name__} · 请核对本地依赖、执行和清理结果",
            }
    base, candidate = runs
    consistent = all(r["cleaned"] and r["source"] == base["source"] for r in runs)
    if not consistent or base["gate"] != "PASS" or candidate["gate"] == "INCONCLUSIVE":
        gate = "INCONCLUSIVE"
    else:
        gate = candidate["gate"]
    return {
        "driver": DRIVER,
        "gate": gate,
        "runs": runs,
        "candidate_gate": candidate["gate"],
        "p95_delta_ms": candidate["load"]["p95"] - base["load"]["p95"],
        "performance_gate": "NOT_ASSESSED",
        "feedback": "ERP-017 · WEB-01 退款后投递旧消息，检查消费者提交前是否复核订单状态。"
        if gate == "BLOCK" and "WEB-01" in candidate["affected"]
        else "",
    }
