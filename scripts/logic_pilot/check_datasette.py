"""Isolated W4.P9 trial. Real Datasette reads, synthetic fault layer, no external URL."""

import argparse
import json
import os
import socket
import sqlite3
import subprocess
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

PAGE = "/working/stock"
ROUTES = ("/working.json", PAGE + ".json", PAGE + "/1.json")
ASSETS = ["/-/static/app.css", "/-/static/table.js"]


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, value):
    with path.open("x", encoding="utf8") as output:
        json.dump(value, output, indent=2, allow_nan=False)


def serve(folder):
    # Loaded by the separate pinned upstream environment. No TestOS dependencies.
    import sys
    from importlib.metadata import version
    from threading import Thread

    import datasette
    import uvicorn
    from datasette.app import Datasette

    if version("datasette") != "0.65.1":
        raise ValueError("Review the new upstream application first")
    (db,) = (folder / "evidence").glob("*/fixtures/*/working.sqlite")
    if not db.resolve().is_relative_to(folder) or db.stat().st_nlink != 1:
        raise ValueError("Expected a private database")
    template = Path(datasette.__file__).parent / "templates" / "base.html"
    html = template.read_text(encoding="utf8")
    marker = "?{{ app_css_hash }}"
    if html.count(marker) != 1:
        raise ValueError("Unexpected template")
    # The UI driver rejects query strings. Only strip the CSS cache key on this copy.
    templates = folder / "templates"
    templates.mkdir()
    (templates / "base.html").write_text(html.replace(marker, ""), encoding="utf8")
    # Retain the old fixture for reproducing previous runs. Both new modes
    # keep the upstream footer and the counter visible on every page.
    if read(folder / "timer.json") == "legacy":
        # Keep visible page text deterministic for TestOS's fresh-context check.
        footer = (template.parent / "_footer.html").read_text(encoding="utf8")
        timer = "{% if query_ms %}&middot; Queries took {{ query_ms|round(3) }}ms{% endif %}"
        if footer.count(timer) != 1:
            raise ValueError("Unexpected query timer")
        (templates / "_footer.html").write_text(footer.replace(timer, ""), encoding="utf8")
    app = Datasette([str(db)], template_dir=str(templates)).app()
    cases = read(folder / "cases.json")["variants"]
    counts = Counter()

    async def handle(scope, receive, send):
        if scope["type"] == "http":
            route = scope["path"]
            if (
                scope["method"] != "GET"
                or scope["query_string"]
                or route not in (*ROUTES, PAGE, *ASSETS)
            ):
                await send(dict(type="http.response.start", status=404, headers=[]))
                await send(dict(type="http.response.body", body=b""))
                return
            if route in ROUTES:
                run = read(folder / "active.json")
                event = ROUTES.index(route)
                index = counts[run["id"], event]
                counts[run["id"], event] += 1
                # Repeated reads beyond the finite model carry no side effects.
                delta = cases[run["name"]]["read_deltas"][event][index] if index < 8 else 0
                if type(delta) is not int or abs(delta) > 1000:
                    raise ValueError("Unexpected delta")
                if delta:
                    with closing(sqlite3.connect(db)) as conn:
                        conn.execute("UPDATE stock SET units=units+? WHERE id=1", (delta,))
                        conn.commit()
                with (folder / "traffic.jsonl").open("a", encoding="utf8") as stream:
                    print(
                        json.dumps(dict(**run, event=event, attempt=index, delta=delta)),
                        file=stream,
                    )
        await app(scope, receive, send)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        save(folder / "port.json", dict(port=port, pid=os.getpid()))
        server = uvicorn.Server(
            uvicorn.Config(
                handle, log_level="error", access_log=False, ws="none", proxy_headers=False
            )
        )

        def stop_on_disconnect():
            sys.stdin.buffer.read(1)
            server.should_exit = True

        Thread(target=stop_on_disconnect, daemon=True).start()
        server.run(sockets=[sock])


def wait_ready(folder, process):
    for _ in range(150):
        if process.poll() is not None:
            break
        try:
            info = read(folder / "port.json")
            port = info["port"]
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                # Windows venv may launch a separate interpreter.
                import psutil

                pid = info["pid"]
                if not (pid == process.pid or psutil.Process(pid).ppid() == process.pid):
                    raise RuntimeError("Unexpected upstream process")
                return f"http://127.0.0.1:{port}", pid
        except (OSError, ValueError):
            time.sleep(0.1)
    raise RuntimeError("Local server unavailable, see server.log")


def discover(folder, origin):
    from testos_cli import local_verification as lv
    from testos_cli import ui_tour
    from testos_gui.tour import Tour

    ui = dict(origin=origin, pages=[PAGE], assets=ASSETS, pixels=True, data_revision="stock_v1")
    _, tour, sha = ui_tour.execute(
        Tour.model_validate(dict(ui, discover=True)), folder, "", chromium_path=lv.browser_pin()[1]
    )
    state = tour["runs"][0]["nodes"][0]["state"]
    choices = [json.loads(s) for s in state.get("candidates", [])]
    eligible = [
        c
        for kind in ("text", "search", "select")
        for c in choices
        if c.get("kind") == kind and c["expect"] == "restore"
    ]
    save(
        folder / "discovery.json",
        dict(
            sha=sha,
            choices=choices,
            findings=tour["findings"],
            gaps=tour["gaps"],
            dynamic=state.get("dynamic_candidates", []),
        ),
    )
    if not eligible:
        raise RuntimeError("No reversible control found")
    if read(folder / "timer.json") == "approved":
        expected = dict(path=PAGE, tag="footer", ordinal=0, kind="duration")
        if expected not in state.get("dynamic_candidates", []):
            raise RuntimeError("Expected synthetic timer not found")
        ui["dynamic_text"] = [expected]
    ui.update(toggles=[eligible[0]])
    return lv.Verification.model_validate(
        dict(
            ui=ui,
            api=dict(
                origin=origin,
                steps=[
                    dict(path=ROUTES[0], expect=dict(database="working")),
                    dict(
                        path=ROUTES[1],
                        expect=dict(filtered_table_rows_count=2, table="stock"),
                        fields=dict(rows="array"),
                        same=["database"],
                    ),
                ],
            ),
            load=dict(path=ROUTES[2], contains="working", seconds=5, p95_ms=2000),
            unchanged=dict(file="working.sqlite", table="stock", rows=2, column="units", total=5),
        )
    )


def run(folder, python, policy, smoke, timer="legacy"):
    from service_policy import policies
    from testos_cli.local_fixture import Fixture, create
    from testos_cli.local_verification import summary, verify

    started = time.monotonic()
    folder.mkdir(parents=True)
    save(folder / "timer.json", timer)
    os.environ["TESTOS_PROJECT_HOME"] = str(folder / "evidence")
    cases = policies(policy)
    save(folder / "cases.json", cases)
    root = folder / "project"
    root.mkdir()
    seed = folder / "source.sqlite"
    with closing(sqlite3.connect(seed)) as conn:
        conn.executescript(
            "CREATE TABLE stock(id INTEGER PRIMARY KEY, units INTEGER);"
            "INSERT INTO stock VALUES (1,3),(2,2);"
        )
    original = seed.read_bytes()
    key = create(root, seed, create(root, seed, "")["digest"])["fixture"]
    fixture = Fixture(root, key)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "LANG")
    }
    with (folder / "server.log").open("x", encoding="utf8") as log:
        process = subprocess.Popen(
            [str(python), "-I", "-B", str(Path(__file__).resolve()), str(folder), "--serve"],
            cwd=folder,
            env=env,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
        )
    records = []
    try:
        origin, pid = wait_ready(folder, process)
        plan = discover(folder, origin).model_copy(update={"observe_pid": pid})
        preview = verify(root, plan, "", fixture=key)
        save(folder / "preview.json", preview)
        digest = preview["digest"]
        names = ["candidate"] if smoke else list(cases["variants"])
        for name in names:
            for repeat in range(1, 2 if smoke else 4):
                trial = dict(name=name, id=len(records) + 1)
                (folder / "active.json").write_text(json.dumps(trial), encoding="utf8")
                result = verify(root, plan, digest, fixture=key)
                observed = summary(root, result["id"], result["sha"])
                restored = (
                    fixture.matches() and original == seed.read_bytes() == fixture.seed.read_bytes()
                )
                row = dict(
                    **trial, repeat=repeat, report=observed, sha=result["sha"], restored=restored
                )
                records.append(row)
                save(folder / f"trial-{trial['id']:02d}.json", row)
                print(
                    name,
                    repeat,
                    observed["gate"],
                    observed["steps"],
                    result["gaps"],
                    restored,
                    flush=True,
                )
                if not restored or observed["recovery"] not in ("UNCHANGED", "RESTORED"):
                    raise RuntimeError("Check the fixture before continuing")
                if observed["gate"] == "INCONCLUSIVE" or (
                    name in ("candidate", "recovery") and observed["gate"] != "PASS"
                ):
                    raise RuntimeError("Investigate the retained control or incomplete measurement")
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=10)
            raise
        if process.returncode:
            raise RuntimeError("Unexpected service exit, see server.log")
    save(
        folder / "run.json",
        dict(
            elapsed=round(time.monotonic() - started, 2), plan=digest, records=records, smoke=smoke
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--timer", choices=["strict", "approved", "legacy"], default="legacy")
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.serve:
        serve(folder)
    elif args.python and args.policy:
        run(
            folder,
            args.python.resolve(strict=True),
            args.policy.resolve(strict=True),
            args.smoke,
            args.timer,
        )
    else:
        parser.error("Supply the Datasette Python executable and frozen self-test policy")
