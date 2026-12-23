"""Exercise three upstream apps through the shipped TestOS CLI services on loopback."""

import json
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from testos_cli.ui_map import load_map, propose, summary
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import ROUTE, Tour

HOST = Path(__file__).with_name("host.py")
NAMES = ("sqlite", "trac", "white")


@contextmanager
def application(home, name, root, port=0, configured=False, *, host=HOST, variant=""):
    start = time.monotonic()
    cmd = [
        home / "env/Scripts/python.exe",
        "-I",
        "-B",
        host,
        name,
        root / "instance",
        home / "white",
        str(port),
    ]
    if configured:
        cmd.append("configured")
    if variant:
        cmd.append("view=" + variant)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as p:
        try:
            info = json.loads(p.stdout.readline())
            assert info["name"] == name and all(v == 200 for v in info["reference"].values())
            info["startup_s"] = round(time.monotonic() - start, 2)
            yield info
        finally:
            if p.poll() is None:
                p.terminate()


def inventory(origin, paths):
    # Independent input: predeclared WSGI routes, rendered with a fresh browser per page.
    # Restricted to public static resources. No query, post, redirect, websocket or cookies.
    assets = set()
    other = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for path in paths:
            context = browser.new_context(
                service_workers="block", viewport={"width": 1366, "height": 768}
            )
            page = context.new_page()
            blocked = []

            def handle(route, request, *, path=path, blocked=blocked):
                req = request
                u = urlsplit(req.url)
                file = Path(u.path)
                first = req.is_navigation_request() and req.url == origin + path
                static = (
                    not req.is_navigation_request()
                    and ROUTE.fullmatch(u.path)
                    and file.suffix
                    in {
                        ".js",
                        ".css",
                        ".svg",
                        ".png",
                        ".woff2",
                        ".woff",
                        ".ico",
                        ".webmanifest",
                        ".ttf",
                        ".jpg",
                    }
                )
                if req.method == "GET" and req.url == origin + u.path and (first or static):
                    res = route.fetch(max_redirects=0, timeout=6500)
                    if res.status == 200:
                        if static:
                            assets.add(u.path)
                        route.fulfill(response=res)
                        return
                blocked.append(req.resource_type)
                route.abort()

            context.route("**/*", handle)
            context.route_web_socket("**/*", lambda socket: socket.close())
            page.goto(origin + path, timeout=18000)
            page.wait_for_timeout(850)
            other[path] = dict(
                blocked=len(blocked),
                controls=page.locator(
                    "a[href],button,input:not([type=hidden]),textarea,select,summary,[role=tab]"
                ).count(),
                forms=page.locator("form").count(),
                canvases=page.locator("canvas").count(),
            )
            context.close()
        browser.close()
    return sorted(assets), other


def run(plan, folder, label):
    start = time.monotonic()
    output, _, sha = execute(plan, folder, "")
    saved, data = load_map(output, sha)
    assert saved == plan
    result = summary(data)
    nodes = data["runs"][0]["nodes"]
    record = dict(
        label=label,
        elapsed=round(time.monotonic() - start, 2),
        id=output.name,
        sha=sha,
        plan_hash=data["plan_hash"],
        **result,
    )
    record["visited"] = [plan.pages[n["page"]] for n in nodes if n["navigation"] == "loaded"]
    record["observed"] = sum(n["state"].get("total", 0) for n in nodes)
    record["reasons"] = sorted({x for n in nodes for x in n["gaps"]})
    record["candidates"] = sum(len(n["state"].get("candidates", [])) for n in nodes)
    print(
        folder.name,
        label,
        record["elapsed"],
        result["status"],
        record["visited"],
        record["reasons"],
        record["observed"],
        record["candidates"],
        flush=True,
    )
    return record, data


def trial(home, root, name, prior, *, host=HOST):
    folder = root / name
    folder.mkdir()
    output = folder / "index.json"
    prev = json.loads((prior / name / "index.json").read_bytes()) if prior else None
    with application(home, name, folder, prev["port"] if prev else 0, host=host) as info:
        paths = list(info["reference"])
        origin = "http://127.0.0.1:" + str(info["port"])
        if prev:
            assert info["reference"] == prev["reference"]
            assets = prev["assets"]
            info["inventory"] = prev["inventory"]
        else:
            start = time.monotonic()
            assets, info["inventory"] = inventory(origin, paths)
            info["inventory_s"] = round(time.monotonic() - start, 2)
        info.update(assets=assets, runs=[])
        print(name, "public static files", len(assets), flush=True)
        output.write_text(json.dumps(info, indent=2))
        for label, pages, files in [("entry", paths[:1], []), ("reviewed", paths, assets)]:
            plan, _ = pin_map(
                Tour(
                    origin=origin,
                    pages=pages,
                    assets=files,
                    explore="state-v1",
                    discover=True,
                    data_revision=name + "-v1",
                    depth=5,
                    max_pages=20,
                )
            )
            row, data = run(plan, folder, label)
            if prev:
                assert row["plan_hash"] == prev["runs"][len(info["runs"])]["plan_hash"]
            info["runs"].append(row)
            output.write_text(json.dumps(info, indent=2))
        try:
            draft, _ = propose(plan, data, "checks")
        except ValueError as exc:
            info["draft"] = str(exc)
        else:
            # Only non-submitting, reversible controls on predeclared, read-only test apps.
            row, _ = run(draft, folder, "reversible")
            if prev:
                assert row["plan_hash"] == prev["runs"][len(info["runs"])]["plan_hash"]
            info["runs"].append(row)
        output.write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    directory = Path(sys.argv[1]).resolve()
    directory.mkdir()
    previous = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    for item in NAMES:
        trial(directory.parent, directory, item, previous)
