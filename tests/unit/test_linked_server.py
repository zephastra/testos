"""Opt-in isolated HTTP, server SQL, Redis batch and cache acceptance."""

import json
import os
import runpy
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from test_agent_review import review, schema, suggest
from test_correlation import C, Q, export
from testos_cli import connection, flow_observer, journey
from testos_cli.local_retest import write
from testos_cli.main import app
from typer.testing import CliRunner

SPEC = (
    "Decrease stock 1 from 10 by 2. Persist the new quantity, insert one event, "
    "deliver exactly one receipt and match the cache. Read back, then undo the changes."
)
BUG = "def receipts(committed, attempts):\n    return attempts if committed else 0\n"
FIX = "def receipts(committed, attempts):\n    return 1 if committed else 0\n"


def scenario():
    dep = dict(path="/stock/{id}", source=1, id_field="id", allowed_id=1)

    def effects(qty, kind):
        return [
            dict(table="stock", change="update", row=dict(id="1", qty=str(qty))),
            dict(table="events", change=kind, row=dict(id="1", item="1")),
        ]

    initial = dict(id=1, qty=10)
    updated = dict(id=1, qty=8)
    return dict(
        document="spec.md",
        line=1,
        sources=["producer.py"],
        steps=[
            dict(method="GET", path="/stock", status=200, expect=initial),
            dict(
                method="PATCH",
                **dep,
                body=dict(delta=2),
                status=200,
                expect=updated,
                effects=effects(8, "insert"),
                correlate=dict(response="id", effect=1, column="id", cache_column="qty"),
            ),
            dict(method="GET", **dep, status=200, expect=updated),
            dict(
                method="DELETE",
                path="/events",
                status=200,
                expect=initial,
                effects=effects(10, "delete"),
            ),
        ],
    )


def bind(cfg, root, port, reader):
    response = {"200": schema(id="integer", qty="integer")}
    write(
        root / "openapi.json",
        {
            "openapi": "3.0.0",
            "paths": {
                "/stock": dict(get=dict(responses=response)),
                "/stock/{id}": dict(
                    parameters=[{"in": "path", "name": "id", "schema": {"type": "integer"}}],
                    patch=dict(requestBody=schema(delta="integer"), responses=response),
                    get=dict(responses=response),
                ),
                "/events": dict(delete=dict(responses=response)),
            },
        },
    )
    (root / "spec.md").write_text(SPEC)
    path = root.parent / "link"
    connection.start(path, root)
    link = connection.operator(path)
    write(path / "target.json", dict(origin=cfg.origin, connection=link.pin))

    def setup(*args):
        result = CliRunner().invoke(app, [*args, "--connection", str(path)], input="y\n")
        assert result.exit_code == 0, (result.output, result.exception)

    columns = [
        flag
        for t, cols in cfg.tables.items()
        for col in cols
        for flag in ("--column", t + "." + col)
    ]
    setup(
        "setup-observer",
        cfg.engine,
        str(cfg.port),
        cfg.database,
        cfg.user,
        "--password-file",
        cfg.password_file,
        *columns,
    )
    secret = root.parent / "receipt-reader"
    secret.write_text(reader)
    for mode, key, extra in [
        ("queue", Q, dict(submitted=["1"], limit_ms=3000)),
        ("eventual", C, dict(initial="empty", expected="8")),
    ]:
        target = root.parent / (mode + ".json")
        write(
            target,
            dict(
                user="reader",
                mode=mode,
                port=port,
                key=key,
                password_file=str(secret),
                deadline_ms=5000,
                **extra,
            ),
        )
        setup("setup-redis", str(target))
    return link


@contextmanager
def lab(engine, image, redis):
    scripts = Path(__file__).parents[2] / "scripts"
    sql_server = runpy.run_path(str(scripts / "check-flow-db.py"))["server"]
    queue = runpy.run_path(str(scripts / "check-redis.py"))["server"]
    with (
        sql_server(engine, image) as (cfg, root, sql, writer),
        queue(redis) as (cache, port, reader),
    ):

        def connect():
            params = dict(host="127.0.0.1", port=cfg.port, user="app_test", password=writer)
            if engine == "postgresql":
                import psycopg

                return psycopg.connect(dbname=cfg.database, **params)
            import pymysql

            return pymysql.connect(database=cfg.database, **params)

        def reset():
            cache.delete(Q)
            cache.set(C, "empty")

        reset()
        log = []
        state = dict(fault="duplicate")

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def call(self):
                log.append(self.command)
                with closing(connect()) as db, db.cursor() as cur:
                    if self.command == "PATCH":
                        delta = json.loads(self.rfile.read(int(self.headers["Content-Length"])))[
                            "delta"
                        ]
                        cur.execute("UPDATE stock SET qty=qty-%s WHERE id=1", (delta,))
                        cur.execute("INSERT INTO events VALUES(1,1)")
                    elif self.command == "DELETE":
                        cur.execute("DELETE FROM events")
                        cur.execute("UPDATE stock SET qty=10 WHERE id=1")
                    cur.execute("SELECT qty FROM stock WHERE id=1")
                    qty = cur.fetchone()[0]
                    db.commit()
                if self.command == "PATCH":
                    count = 0 if state["fault"] == "missing" else state["produce"](True, 2)
                    items = [dict(id="1", success=True, elapsed_ms=1)] * count + [dict(closed=True)]
                    cache.set(C, "wrong" if state["fault"] == "cache" else str(qty))
                    cache.rpush(Q, *(json.dumps(i) for i in items))
                elif self.command == "DELETE" and state["fault"] != "residue":
                    reset()
                payload = json.dumps(dict(id=1, qty=qty)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_PATCH = do_DELETE = call

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            cfg.origin = f"http://127.0.0.1:{http.server_port}"
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                link = bind(cfg, root, port, reader)
                yield link, sql, reset, state, log
            finally:
                http.shutdown()
                thread.join()


def exercise(resources, output, draft, repair):
    link, sql, reset, state, log = resources
    root = link.project
    assert journey.Draft.model_validate(draft) == journey.Draft.model_validate(scenario())
    config = journey.guide(root)["configuration"]
    assert config["database"] in ("postgresql", "mysql")
    assert config["effect_values"] == "exact_text_or_null"
    assert config["queue_profile"] and config["cache_profile"]
    invalid = scenario()
    invalid["steps"][1]["effects"][0]["row"]["id"] = 1
    path = root / "testos-journey.json"
    (root / "producer.py").write_text(BUG)
    write(path, invalid)
    assert suggest(link, objective="journey")["missing"] == ["exact_database_text_or_null"]
    path.write_text(json.dumps(draft))
    state["produce"] = lambda committed, attempts: attempts if committed else 0
    proposal = suggest(link, objective="journey")
    assert proposal["status"] == "DRAFT", proposal
    assert not log
    review(link, ["y", "-", "y", "y", "y"])
    assert link.inspect()["state"] == "AVAILABLE" and not log

    def confirm():
        return CliRunner().invoke(app, ["confirm-recovery", "--project", str(root)], input="y\n")

    for fault, why in [
        ("duplicate", "delivery_mismatch"),
        ("missing", "delivery_mismatch"),
        ("cache", "cache_mismatch"),
        ("residue", None),
    ]:
        state["fault"] = fault
        before = len(log)
        result = link.run()
        stage = result["stages"][0]
        print(fault, result["gate"], stage["recovery"], result.get("diagnostic"))
        assert result["gate"] == ("BLOCK" if why else "INCONCLUSIVE"), result
        assert stage["recovery"] == "REQUIRED"
        assert len(log) == before + (2 if why else 4)
        assert link.propose_retest()["state"] == "RECOVERY_REQUIRED"
        if why:
            assert stage["steps"][1]["reason"] == why
            assert result["diagnostic"]["checks"]["database_matched"]
            assert sql("SELECT qty FROM stock;") == "8"
            assert confirm().exit_code != 0
            sql("DELETE FROM events; UPDATE stock SET qty=10 WHERE id=1;")
        if fault == "duplicate":
            pending = flow_observer.location(root) / "pending.json"
            original = pending.read_bytes()
            stripped = json.loads(original)
            del stripped["profiles"]
            pending.write_text(json.dumps(stripped))
            assert confirm().exit_code != 0
            pending.write_bytes(original)
            rebound = CliRunner().invoke(
                app,
                ["setup-redis", str(root.parent / "queue.json"), "--connection", str(link.root)],
                input="y\n",
            )
            assert rebound.exit_code != 0
        assert confirm().exit_code != 0
        reset()
        confirmed = confirm()
        assert confirmed.exit_code == 0, confirmed.output
        if fault == "duplicate":
            assert result["diagnostic"]["observations"]["duplicates"] == 1
            fixed, produce = repair(result)
            (root / "producer.py").write_text(fixed)
            state["produce"] = produce
            assert not produce(False, 2) and produce(True, 2) == 1
        state["fault"] = "none"
        assert suggest(link, "propose_retest")["state"] == "NEEDS_APPROVAL"
        review(link, ["y"])
        assert link.inspect()["previous"] == result["receipt"]
        after = link.run()
        assert after["gate"] == "PASS", after
        assert after["stages"][0]["recovery"] == "UNCHANGED"
        assert after["retest_delta"]["implementation_changed"] == (fault == "duplicate")
        export(link, output / (fault + ".json"), after)
        assert sql("SELECT qty FROM stock;") == "10" and sql("SELECT COUNT(*) FROM events;") == "0"
        if fault != "residue":
            assert suggest(link, "propose_retest")["state"] == "NEEDS_APPROVAL"
            review(link, ["y"])
            link.inspect()


@pytest.mark.parametrize("engine", ["postgresql", "mysql"])
def test_server(engine, tmp_path):
    image = os.getenv("TESTOS_LINKED_" + engine.upper())
    redis = os.getenv("TESTOS_CORRELATION_IMAGE")
    if not image or not redis:
        pytest.skip("Opt in with disposable local SQL and Redis images")
    with lab(engine, image, redis) as resources:
        exercise(
            resources,
            tmp_path,
            scenario(),
            lambda _: (FIX, lambda committed, attempts: 1 if committed else 0),
        )
