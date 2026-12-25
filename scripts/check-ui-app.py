"""Run unmodified Swagger UI assets against an isolated read-only example specification."""

import asyncio
import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any
from unittest.mock import patch

from playwright.async_api import APIResponse, Route
from testos_cli.ui_client import dispatch
from testos_cli.ui_report import render
from testos_gui.tour import Tour, run_tour
from testos_kernel.ui_review import review

assets = Path("work/ui-independent/node_modules/swagger-ui-dist")
root = Path("work/ui-independent/reports")
files = {"swagger-ui-bundle.js": "application/javascript", "swagger-ui.css": "text/css"}
assert json.loads((assets / "package.json").read_text())["version"] == "5.17.14"
html = b"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Local API</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="/swagger-ui.css"></head><body><div id="app"></div>
<script src="/swagger-ui-bundle.js"></script><script src="/init.js"></script></body></html>"""
init = b"""SwaggerUIBundle({dom_id:"#app",validatorUrl:null,supportedSubmitMethods:[],
 spec:{openapi:"3.0.0",info:{title:"Local catalog",version:"1.0"},paths:{
 "/books":{get:{summary:"List books",operationId:"listBooks",responses:{
 "200":{description:"OK"}}}}}}})"""
received: list[str] = []
policy = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src data: 'self'"
observations: list[dict[str, Any]] = []
fetch = Route.fetch


async def observe_fixture(route: Route, **kwargs: Any) -> APIResponse:
    """Compare our known test document before fulfillment. Never save response content."""
    response = await fetch(route, **kwargs)
    if route.request.resource_type == "document" and route.request.url == url:
        body = await response.body()
        observations.append({
            "same_bytes": body == html,
            "bytes": len(body),
            "script_tags": body.lower().count(b"<script"),
            "same_policy": response.headers.get("content-security-policy") == policy,
        })
    return response


class Handler(BaseHTTPRequestHandler):
    def handle(self) -> None:
        try:
            super().handle()
        except ConnectionResetError:
            pass

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        received.append(self.path)
        name = self.path[1:]
        if self.path == "/":
            content, kind = html, "text/html"
        elif name == "init.js":
            content, kind = init, "application/javascript"
        elif name in files:
            content, kind = (assets / name).read_bytes(), files[name]
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Cache-Control", "no-store, no-transform")
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header(
            "Content-Security-Policy",
            policy,
        )
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def run(**changes: Any) -> dict[str, Any]:
    req = {"url": url, "pixels": True, **changes}
    preview = dispatch(root, {**req, "action": "preview"})
    result = dispatch(
        root, {**req, "action": "run", "approved": preview["digest"], "ticket": preview["ticket"]}
    )
    data: dict[str, Any] = result["report"]
    print(
        result["folder"], data["status"], data["coverage"], data["gaps"][:4], data["findings"][:3]
    )
    assert data["coverage"]["loaded"] > 0
    return data


with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/"
    try:
        if os.getenv("TESTOS_FLOW_PACKAGE"):
            from check_mixed import verify

            verify(url, init, root, received)
        first = run()
        assert received == ["/"]
        paths = first["runs"][0]["nodes"][0]["state"]["suggested_assets"]
        assert set(paths) == {"/init.js", "/swagger-ui-bundle.js", "/swagger-ui.css"}
        second = run(assets=paths)
        state = second["runs"][0]["nodes"][0]["state"]
        print("Components", state.get("candidates"), "structure", state["items"][:6])
        actions = [json.loads(c) for c in state["candidates"]]
        assert actions
        with patch.object(Route, "fetch", observe_fixture):
            final = run(assets=paths, toggles=actions[:1], mobile=True, dark=True)
        assert set(received) <= {"/", *paths}
        assert final["coverage"]["verified"] == 4 and not final["coverage"]["failed"]
        assert "/books" not in received
    finally:
        server.shutdown()
        thread.join()

# Repeat independently of host HTTP middleware using the same published asset bytes.
spec = Tour.model_validate(
    {
        "origin": "http://127.0.0.1",
        "pages": ["/"],
        "assets": paths,
        "toggles": actions[:1],
        "views": ["desktop", "mobile"],
        "themes": ["light", "dark"],
        "pixels": True,
    }
)
payload = {
    "/": html.decode(),
    "/init.js": init.decode(),
    **{"/" + f: (assets / f).read_text(encoding="utf8") for f in files},
}
runs, images = asyncio.run(run_tour(spec, payload))
output = {**review(runs, 1), "runs": runs}
print(output["coverage"], output["status"], output["gaps"], output["findings"][:3])
folder = root / ("isolated-" + final["run_id"])
folder.mkdir()
for group in runs:
    for node in group["nodes"]:
        key = node["key"]
        if key in images:
            node["sha256"] = hashlib.sha256(images[key]).hexdigest()
            (folder / (key + ".png")).write_bytes(images[key])
(folder / "report.html").write_text(render(output), encoding="utf8")
(folder / "tour.json").write_text(json.dumps(output), encoding="utf8")
assert output["coverage"]["verified"] == 4 and not output["coverage"]["failed"]
intact = len(observations) == 4 and all(
    r["same_bytes"] and r["same_policy"] for r in observations
)
comparison = {
    "http_run": final["run_id"],
    "http_status": final["status"],
    "isolated_status": output["status"],
    "expected": {"bytes": len(html), "script_tags": html.lower().count(b"<script")},
    "http_documents": observations,
    "http_gaps": final["gaps"],
    "http_content_intact": intact,
    "business_api_called": "/books" in received,
}
evidence = root / ("comparison-" + final["run_id"] + ".json")
evidence.write_text(json.dumps(comparison, indent=2), encoding="utf8")
print("HTTP comparison", evidence, "intact", intact)
if not intact or "INCOMPLETE" in (final["status"], output["status"]):
    raise SystemExit(2)
if final["status"] != "OBSERVED" or output["status"] != "OBSERVED":
    raise SystemExit(1)
