"""Protocol for a trusted test harness. The harness is regular project code, not a sandbox."""

import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx


def serve(factory: Callable[[Path, str], Any], *, asgi: bool = False) -> None:
    """Call once from a reviewed script. Instantiate an isolated app per request."""
    message = json.loads(sys.stdin.buffer.read(8193))
    path = Path(message["database"])
    if path.name != "working.sqlite" or not path.is_file():
        raise ValueError("Managed fixture required")
    app = factory(path, message["role"])
    method = message["method"]
    content_type = (
        "application/json" if message.get("json") else "application/x-www-form-urlencoded"
    )
    args = dict(
        headers={"Content-Type": content_type} if method == "POST" else {},
        content=message["body"].encode("ascii"),
    )
    url = "http://testos.invalid" + message["path"]

    async def request() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), trust_env=False, follow_redirects=False
        ) as client:
            return await client.request(method, url, **args)

    if asgi:
        result = asyncio.run(request())
    else:
        with httpx.Client(
            transport=httpx.WSGITransport(app=app), trust_env=False, follow_redirects=False
        ) as sync_client:
            result = sync_client.request(method, url, **args)
    if len(result.content) > 256_000:
        raise ValueError("Unexpected response size")
    print(
        json.dumps(
            dict(
                status=result.status_code,
                media=result.headers.get("content-type", "").split(";")[0].lower(),
                body=result.content.decode("utf-8") if method == "GET" else "",
            )
        )
    )
