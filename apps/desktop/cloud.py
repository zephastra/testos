"""Restricted API bridge. Never persist session credentials or execute server code."""

import http.client
import json
from typing import Any
from urllib.parse import urlsplit

from testos_kernel.machines import compare

Row = dict[str, Any]
ENDPOINTS = {
    "projects": ("GET", "/projects"),
    "share_run": ("POST", "/project-summaries"),
    "login": ("POST", "/auth/login"),
    "logout": ("POST", "/auth/logout"),
    "me": ("GET", "/auth/me"),
    "requirements": ("GET", "/requirements"),
    "test_case": ("GET", "/test-cases"),
    "dataset": ("GET", "/datasets"),
    "tasks": ("GET", "/ai/tasks"),
    "plan": ("POST", "/ai/tasks"),
    "targets": ("GET", "/ai/targets"),
    "register": ("POST", "/desktop/register"),
    "pulse": ("POST", "/desktop/heartbeat"),
    "jobs": ("GET", "/desktop/jobs"),
    "queue": ("POST", "/desktop/jobs"),
    "complete": ("POST", "/desktop/complete"),
    "nodes": ("GET", "/execution-nodes"),
}


def exchange(req: Row) -> Any:
    api = urlsplit(req["api"].strip())
    if (
        not api.hostname
        or api.username
        or api.password
        or api.fragment
        or api.query
        or api.path.rstrip("/") not in ("", "/api")
        or not (
            api.scheme == "https"
            or api.scheme == "http"
            and api.hostname in {"localhost", "127.0.0.1", "::1"}
        )
    ):
        raise ValueError("请填写 HTTPS API 或本机开发 API")
    action = req["action"]
    if action == "publish":
        base = req["base"]
        if type(base) is not int or base < 0:
            raise ValueError("Invalid base version")
        method, path = "POST", f"/desktop/assets/{base}"
    else:
        method, path = ENDPOINTS[action]
    headers = {"Content-Type": "application/json"}
    if action != "login":
        headers["Authorization"] = "Bearer " + req["session"]
    client = http.client.HTTPSConnection if api.scheme == "https" else http.client.HTTPConnection
    conn = client(api.hostname, api.port, timeout=15)
    try:
        conn.request(
            method,
            api.path.rstrip("/") + path,
            json.dumps(req.get("body", {})) if method == "POST" else None,
            headers,
        )
        res = conn.getresponse()
        data = res.read(8000001)
        if len(data) > 8000000:
            raise ValueError("响应过大，请在 Web 端查看")
        if not 200 <= res.status < 300:
            reason = {
                401: "请重新登录",
                403: "当前账号无权执行",
                404: "请检查 API 地址及服务器版本",
                409: "版本或状态冲突，请刷新后复核",
                422: "检查字段、模型、授权目标和引用版本",
                503: "执行节点不可用",
            }
            raise ValueError(f"HTTP {res.status} · " + reason.get(res.status, "请求失败"))
        return json.loads(data) if data else {}
    finally:
        conn.close()


def cloud(req: Row) -> Any:
    if req["action"] == "evaluate":
        job = req["job"]
        result = compare(job["rule"], job["candidate"])
        return exchange(
            {
                **req,
                "action": "complete",
                "body": {"installation": req["installation"], "task": job["id"], "result": result},
            }
        )
    return exchange(req)
