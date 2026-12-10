import hmac
import os
import random
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from fastapi import Path as URLPath
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field


@dataclass
class FaultState:
    latency_ms: float = 0.0
    error_rate: float = 0.0
    error_status: int = 500
    empty_response: bool = False
    lock: threading.Lock = threading.Lock()


class FaultConfig(BaseModel):
    latency_ms: float = Field(default=0.0, ge=0, le=60_000)
    error_rate: float = Field(default=0.0, ge=0, le=1)
    error_status: int = Field(default=500, ge=400, le=599)
    empty_response: bool = False


state = FaultState()
app = FastAPI(title="TestOS Reference Target")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/faults")
def get_faults() -> dict[str, float | int | bool]:
    with state.lock:
        return {
            "latency_ms": state.latency_ms,
            "error_rate": state.error_rate,
            "error_status": state.error_status,
            "empty_response": state.empty_response,
        }


@app.post("/faults")
def set_faults(config: FaultConfig) -> dict[str, float | int | bool]:
    with state.lock:
        state.latency_ms = config.latency_ms
        state.error_rate = config.error_rate
        state.error_status = config.error_status
        state.empty_response = config.empty_response
    return get_faults()


@app.get("/work")
def work() -> dict[str, object]:
    with state.lock:
        latency_ms = state.latency_ms
        error_rate = state.error_rate
        error_status = state.error_status
        empty_response = state.empty_response

    if latency_ms > 0:
        time.sleep(latency_ms / 1000)
    if error_rate > 0 and random.random() < error_rate:
        raise HTTPException(status_code=error_status, detail="injected fault")
    if empty_response:
        return {}
    return {"status": "ok", "processed": True}


# Isolated fixture target. Control operations require a server-side fixture key.
Namespace = Annotated[str, URLPath(pattern=r"^[a-f0-9-]{32,36}$")]


@contextmanager
def _sandbox_db() -> Iterator[sqlite3.Connection]:
    path = Path(os.getenv("TESTOS_REFERENCE_DATA_DB", "work/reference-sandboxes.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.execute(
        "CREATE TABLE IF NOT EXISTS sandboxes (id TEXT PRIMARY KEY, "
        "stock INTEGER NOT NULL, coupon_used INTEGER NOT NULL, orders INTEGER NOT NULL)"
    )
    try:
        with db:
            yield db
    finally:
        db.close()


def _fixture_key(key: str | None) -> None:
    expected = os.getenv("TESTOS_FIXTURE_KEY")
    if not expected:
        raise HTTPException(503, "fixture control is not configured")
    if not key or not hmac.compare_digest(key, expected):
        raise HTTPException(403, "invalid fixture key")


@app.post("/sandbox-control/{namespace}")
def prepare_sandbox(
    namespace: Namespace, x_testos_fixture_key: str | None = Header(default=None)
) -> dict[str, str | bool]:
    _fixture_key(x_testos_fixture_key)
    with _sandbox_db() as db:
        db.execute("INSERT OR IGNORE INTO sandboxes VALUES (?,3,0,0)", (namespace,))
    return {"namespace": namespace, "prepared": True}


@app.delete("/sandbox-control/{namespace}")
def clean_sandbox(
    namespace: Namespace, x_testos_fixture_key: str | None = Header(default=None)
) -> dict[str, str | bool]:
    _fixture_key(x_testos_fixture_key)
    with _sandbox_db() as db:
        db.execute("DELETE FROM sandboxes WHERE id=?", (namespace,))
    return {"namespace": namespace, "cleaned": True}


@app.get("/sandbox/{namespace}/state")
def sandbox_state(namespace: Namespace) -> dict[str, int | bool]:
    with _sandbox_db() as db:
        row = db.execute(
            "SELECT stock,coupon_used,orders FROM sandboxes WHERE id=?", (namespace,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "sandbox not found")
    return {"stock": row[0], "coupon_used": bool(row[1]), "orders": row[2]}


class SandboxOrder(BaseModel):
    coupon: str = Field(default="", max_length=20)


@app.post("/sandbox/{namespace}/order")
def sandbox_order(namespace: Namespace, payload: SandboxOrder) -> dict[str, str | int]:
    with _sandbox_db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT stock,coupon_used FROM sandboxes WHERE id=?", (namespace,)
        ).fetchone()
        if not row:
            raise HTTPException(404, "sandbox not found")
        if row[0] < 1:
            raise HTTPException(409, "库存不足")
        if payload.coupon and (payload.coupon != "TEST10" or row[1]):
            raise HTTPException(409, "优惠券无效或已使用")
        db.execute(
            "UPDATE sandboxes SET stock=stock-1,coupon_used=MAX(coupon_used,?),orders=orders+1 "
            "WHERE id=?",
            (int(bool(payload.coupon)), namespace),
        )
    return {"message": "订单成功", "discount": 10 if payload.coupon else 0, "stock": row[0] - 1}


@app.get("/sandbox/{namespace}/shop", response_class=HTMLResponse)
def sandbox_shop(namespace: Namespace) -> HTMLResponse:
    state = sandbox_state(namespace)
    return HTMLResponse(
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>隔离测试商店</title>
<body><h1>隔离测试商店</h1>
<p>本运行独立库存，不影响其他运行。</p>
<label for="coupon">优惠券</label><input id="coupon"><button id="place-order">提交下单</button>
<p id="stock">剩余库存：STOCK</p>
<p id="result">尚未下单</p><script>
    document.querySelector('#place-order').onclick=async()=>{
      const r=await fetch('order',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({coupon:document.querySelector('#coupon').value})});
      const data=await r.json();
      document.querySelector('#result').textContent=r.ok?data.message+'；优惠'+data.discount:data.detail;
      if(r.ok)document.querySelector('#stock').textContent='剩余库存：'+data.stock;
    };
    </script></body></html>""".replace("STOCK", str(state["stock"]))
    )
