"""Opt-in local trial using disposable PostgreSQL and Redis plus a restarted process."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path


def worker() -> None:
    import psycopg
    import redis

    if os.getenv("TESTOS_TEST_STANDBY") == "1":
        print("READY", flush=True)
    data = json.load(sys.stdin)
    with redis.Redis(
        host="127.0.0.1",
        port=data["port"],
        username="worker",
        password=data["reader"],
        socket_timeout=2,
    ) as queue:
        job, qty = json.loads(queue.lindex("testos:jobs", data["index"]))
        with psycopg.connect(
            host="127.0.0.1",
            port=data["sql_port"],
            dbname="testos_lab",
            user="app_test",
            password=data["writer"],
            connect_timeout=3,
        ) as db:
            with db.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM events WHERE item=%s", (job,))
                done = cursor.fetchone()[0] != 0
                apply, current = data["policy"][int(done)]
                if apply:
                    cursor.execute(
                        "INSERT INTO events (id,item,amount) VALUES (%s,%s,%s)",
                        (data["attempt"], job, qty),
                    )
        if data["crash"]:
            # Committed job, no acknowledgement or cache update.
            os._exit(47)
        time.sleep(data["delay_ms"] / 1000)
        cache = json.loads(queue.get("testos:cache") or "[]")
        queue.set("testos:cache", json.dumps([*cache, [job, qty if current else 0]]))


def exercise(dest: Path, pg_image: str, redis_image: str, policy: list[list[bool]]) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import ExitStack
    from runpy import run_path

    from testos_cli import (
        async_observation,
        brokers,
        check_pack,
        connection,
        flow_observer,
        observer_plugins,
    )
    from testos_cli.local_retest import read, write
    from testos_cli.project_scan import fingerprint

    here = Path(__file__).resolve().parent
    database = run_path(str(here / "check-flow-db.py"))["server"]
    broker = run_path(str(here / "check-redis.py"))["server"]
    if not (
        len(policy) == 2 and all(len(p) == 2 and all(type(v) is bool for v in p) for p in policy)
    ):
        raise ValueError("Only a synthetic worker decision table is supported")
    dest.mkdir()
    with (
        database("postgresql", pg_image) as (cfg, root, sql, writer),
        broker(redis_image) as (queue, port, reader),
        ExitStack() as services,
    ):
        sql(
            "TRUNCATE events,stock;ALTER TABLE events ADD COLUMN amount INTEGER NOT NULL DEFAULT 0;"
        )
        cfg.tables = {"stock": ["id", "qty"], "events": ["id", "item", "amount"]}
        private = root.parent
        secret = private / "redis-reader"
        secret.write_text(reader, encoding="utf8")
        worker_secret = secrets.token_hex(16)
        queue.acl_setuser(
            "worker",
            enabled=True,
            passwords=["+" + worker_secret],
            keys=["testos:jobs", "testos:cache"],
            commands=["+lindex", "+get", "+set"],
        )
        folder = flow_observer.location(root)
        folder.mkdir(parents=True)
        write(folder / "reader.json", cfg.model_dump())
        profile = private / "sources.json"
        sequence = os.getenv("TESTOS_TEST_SEQUENCE", "")
        handoffs = []
        if lag := os.getenv("TESTOS_TEST_HANDOFF_MS"):
            handoffs.append(dict(source="database", target="worker", max_lag_ms=int(lag)))
        join = sequence in ("join", "early", "swapped")
        if not join and sequence not in ("", "ordered", "reversed"):
            raise ValueError("Unexpected sequence")
        pairs = [[1, 17], [2, 23]] if sequence else [[1, 17]]
        edges = [[1, 3], [2, 3]]
        if join:
            pairs.append([3, 40])
        endpoint = dict(port=port, user="reader", password_file=str(secret))
        for mode, key, params in (
            ("queue", "testos:jobs", dict(submitted=[str(i) for i, _ in pairs], limit_ms=10000)),
            ("eventual", "testos:cache", dict(initial="[]", expected=json.dumps(pairs))),
        ):
            endpoint_file = async_observation.location(root, mode)
            endpoint_file.parent.mkdir(parents=True, exist_ok=True)
            write(
                endpoint_file,
                dict(
                    project=str(root),
                    config=dict(endpoint, mode=mode, key=key, deadline_ms=10000, **params),
                ),
            )
        retained = []
        publishers = {}
        consumers = {}
        consume = os.getenv("TESTOS_CONSUME_AUDIT") == "1"
        if os.getenv("TESTOS_AUDIT_BROKERS") == "1":
            audit = run_path(str(here / "check-brokers.py"))
            for name in ("rabbit", "kafka"):
                spec, publish, consumer = services.enter_context(audit[name + "_server"](private))
                limits = {"max_ready" if name == "rabbit" else "min_end_offset": len(pairs)}
                spec = spec.model_copy(update=limits)
                observer_plugins.manage(root, "install", spec.mode + "_observer", "1")
                location = brokers.location(root, spec.mode)
                location.parent.mkdir(parents=True, exist_ok=True)
                write(location, dict(project=str(root), config=spec.model_dump()))
                retained.append(spec.mode)
                if consume:
                    consumers[spec.mode] = consumer
                if os.getenv("TESTOS_OMIT_AUDIT") != spec.mode:
                    publishers[spec.mode] = publish
            audit["wait"](lambda: brokers.rabbitmq(root, brokers.configured(root, "rabbitmq")))
        rule = dict(
            method="delivery_trace",
            limit=0,
            reference=dict(
                operations=[dict(op=i, value=v) for i, v in pairs],
                **(dict(handoffs=handoffs) if handoffs else {}),
                **(dict(precedence=edges) if join else dict(sequential=True) if sequence else {}),
                deadline_ms=10000 if retained or sequence else 5500,
                **(dict(retained=retained) if retained else {}),
                **(dict(consumers=retained) if consumers else {}),
                **(dict(ordered=True) if consumers and not join else {}),
            ),
        )
        manifest = dict(format="testos-checks/1", checks=[rule])
        connection.start(private / "link", root)
        if sequence:
            generate = [
                sys.executable,
                "-I",
                "-m",
                "testos_cli.main",
                "delivery-plan",
                "--connection",
                str(private / "link"),
                "--from-profiles",
                *(["--precedence", json.dumps(edges)] if join else ["--sequential"]),
            ]
            if handoffs:
                generate.extend(["--handoffs", json.dumps(handoffs)])
            if retained:
                generate.extend(["--retained", ",".join(retained)])
            if consumers:
                generate.extend(["--consumers", ",".join(retained)])
                if not join:
                    generate.append("--ordered")
            proposed_rule = json.loads(subprocess.check_output(generate, timeout=30))
            if proposed_rule["plan"] != manifest:
                raise ValueError("Generated plan differs from independent expectations")
            subprocess.check_output([*generate, "--approve", proposed_rule["digest"]], timeout=30)
            if read(root / check_pack.NAME) != manifest:
                raise ValueError("Reviewed plan changed")
        else:
            write(root / check_pack.NAME, manifest)
        link = connection.operator(private / "link")
        guide = link.inspect_project()["guide"]["delivery_sources"]
        positions = [1, 1, 2, 2, 2, 3]
        if os.getenv("TESTOS_FIXTURE_MAPPING"):
            proposed = read(Path(os.environ["TESTOS_FIXTURE_MAPPING"]).absolute())
            if proposed["shape"] != fingerprint(list(cfg.tables.items())):
                raise ValueError("Fixture layout changed")
            positions = proposed["positions"]
        preview_config = link.propose_test_plan(
            objective="delivery_sources", operations=positions, asset=guide["asset"]
        )
        if preview_config["status"] != "CONFIG_PREVIEW":
            raise ValueError("Could not draft the reader configuration")
        draft = [
            sys.executable,
            "-I",
            "-m",
            "testos_cli.main",
            "draft-delivery",
            str(profile),
            "--connection",
            str(private / "link"),
            "--positions",
            ",".join(map(str, positions)),
            "--asset",
            guide["asset"],
        ]
        review = json.loads(subprocess.check_output(draft, timeout=30))
        if review["sources"]["database"] != dict(table="stock", op="id", value="qty") or review[
            "sources"
        ]["worker"] != dict(table="events", op="item", value="amount"):
            raise ValueError("Unexpected draft")
        created = json.loads(
            subprocess.check_output([*draft, "--approve", review["digest"]], timeout=30)
        )
        if created["profile"] != preview_config["profile"]:
            raise ValueError("Configuration changed")
        capture = private / "capture"
        cli = [
            sys.executable,
            "-I",
            "-m",
            "testos_cli.main",
            "capture-delivery",
            str(profile),
            str(capture),
            "--connection",
            str(private / "link"),
        ]
        preview = json.loads(subprocess.check_output(cli, timeout=30))
        if preview["status"] != "PREVIEW" or preview["execution"] != "NOT_RUN":
            raise RuntimeError("No capture preview")

        worker_cmd = [sys.executable, "-I", __file__, "worker"]
        standby = os.getenv("TESTOS_TEST_STANDBY") == "1"
        workers = []
        producer = None
        if handoffs or standby:
            # Keep container CLI startup outside the measured path in both worker modes.
            # Use the application role for fixture writes, never the observer.
            import psycopg

            producer = services.enter_context(
                psycopg.connect(
                    host="127.0.0.1",
                    port=cfg.port,
                    dbname="testos_lab",
                    user="app_test",
                    password=writer,
                    autocommit=True,
                    connect_timeout=3,
                )
            )
        if standby:
            # A warm worker receives no task or connection details before READY.
            for _ in range(len(pairs) + 1):
                child = services.enter_context(
                    subprocess.Popen(
                        worker_cmd,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                    )
                )
                services.callback(child.kill)
                workers.append(child)
            with ThreadPoolExecutor(max_workers=len(workers)) as preflight:
                try:
                    for child in workers:
                        assert child.stdout is not None
                        if (
                            preflight.submit(child.stdout.readline).result(timeout=30).strip()
                            != b"READY"
                        ):
                            raise RuntimeError("Standby worker unavailable")
                except TimeoutError:
                    child.kill()
                    raise

        def execute(attempt: int, crash: bool, delay: int) -> int:
            request = dict(
                port=port,
                reader=worker_secret,
                sql_port=cfg.port,
                writer=writer,
                crash=crash,
                attempt=attempt,
                delay_ms=delay,
                policy=policy,
                index=max(0, attempt - 2),
            )
            if standby:
                child = workers[attempt - 1]
                child.communicate(json.dumps(request).encode(), timeout=10)
                code = child.returncode
            else:
                code = subprocess.run(
                    worker_cmd,
                    input=json.dumps(request),
                    capture_output=True,
                    text=True,
                    timeout=10,
                ).returncode
            if code != (47 if crash else 0):
                raise RuntimeError(f"Unexpected worker exit {code}")
            return code

        def produce() -> list[int]:
            exits = []
            order = pairs[::-1] if sequence == "reversed" else pairs
            if sequence == "early":
                order = [pairs[0], pairs[2], pairs[1]]
            if sequence == "swapped":
                order = [pairs[1], pairs[0], pairs[2]]
            batch = []
            for index, (job, qty) in enumerate(order):
                if producer is not None:
                    producer.execute("INSERT INTO stock (id,qty) VALUES (%s,%s)", (job, qty))
                else:
                    sql(f"INSERT INTO stock (id,qty) VALUES ({job},{qty})")
                queue.rpush("testos:jobs", json.dumps([job, qty]))
                body = json.dumps([job, qty if not consumers or policy[1][1] else 0])
                if "rabbitmq" in publishers:
                    publishers["rabbitmq"](body)
                # One JVM launch per partition, preserving the actual submission order.
                batch.append(body)
                if index + 1 == len(order) and "kafka" in publishers:
                    delivery = pool.submit(publishers["kafka"], "\n".join(batch))
                if index == 0:
                    exits.append(execute(1, True, 0))
                    time.sleep(0.15)
                    exits.append(execute(2, False, 250))
                else:
                    exits.append(execute(index + 2, False, 0))
                if index + 1 < len(order):
                    time.sleep(0.45)
            if "kafka" in publishers:
                delivery.result(timeout=15)
            return exits

        initial = flow_observer.capture(cfg)
        try:
            with (
                ThreadPoolExecutor(max_workers=3) as pool,
                subprocess.Popen(
                    [*cli, "--approve", preview["digest"]],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                ) as proc,
            ):
                try:
                    assert proc.stderr is not None
                    ready = pool.submit(proc.stderr.readline).result(timeout=30)
                    if json.loads(ready) != {"status": "READY"}:
                        raise RuntimeError("Not ready for synthetic traffic")
                    exits = produce()
                    output, errors = proc.communicate(timeout=30)
                    if proc.returncode or json.loads(output)["status"] != (
                        "AWAITING_CONSUMERS" if consumers else "CAPTURED"
                    ):
                        raise RuntimeError(f"Capture incomplete {output[:180]!r}")
                finally:
                    if proc.poll() is None:
                        proc.kill()
            payload = read(check_pack.file(capture, 1))
            stats = read(capture / "capture.json")
            if stats["sample"] != fingerprint(payload):
                raise RuntimeError("Unexpected sample")
            if consumers:
                # Separate disposable fixture consumers run only after the counting window closes.
                rows = consumers["rabbitmq"](
                    "queues/%2F/job-test/get",
                    dict(count=513, ackmode="ack_requeue_false", encoding="auto", truncate=1024),
                    "POST",
                )
                if len(rows) != stats["retained"]["rabbitmq"]["after"] or any(
                    r["message_count"] for r in rows[-1:]
                ):
                    write(
                        dest / "queue-gap.json",
                        dict(
                            retained=stats["retained"]["rabbitmq"]["after"],
                            received=len(rows),
                            remaining=rows[-1]["message_count"] if rows else None,
                            gate="INCONCLUSIVE",
                        ),
                    )
                    raise ValueError("Queue did not drain as observed")
                size = stats["retained"]["kafka"]["after"]
                if size > 512:
                    raise ValueError("Oversize export")
                logs = {"rabbitmq": [r["payload"] for r in rows], "kafka": []}
                if size:
                    logs["kafka"] = consumers["kafka"](
                        "console-consumer",
                        "--topic",
                        "work-log",
                        "--partition",
                        "0",
                        "--offset",
                        "0",
                        "--max-messages",
                        str(size),
                        "--timeout-ms",
                        "10000",
                    ).splitlines()
                if len(logs["kafka"]) != size:
                    raise ValueError("Incomplete partition export")
                exports = dict(
                    capture=fingerprint(stats),
                    logs={
                        k: dict(
                            closed=True,
                            events=[
                                dict(op=op, value=value) for op, value in map(json.loads, values)
                            ],
                        )
                        for k, values in logs.items()
                    },
                )
                export = dest / "consumers.json"
                write(export, exports)
                joined = private / "joined"
                subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-m",
                        "testos_cli.main",
                        "join-delivery",
                        str(capture),
                        str(export),
                        str(joined),
                    ],
                    timeout=30,
                    check=True,
                )
                write(dest / "initial-capture.json", stats)
                write(dest / "initial-sample.json", payload)
                stats = read(joined / "capture.json")
                payload = read(check_pack.file(joined, 1))
                if stats["sample"] != fingerprint(payload):
                    raise ValueError("Joined observation changed")
            if any(not payload[s]["events"] for s in ("database", "message", "worker", "cache")):
                write(dest / "incomplete-observation.json", payload)
                raise ValueError("Required service did not deliver during observation")
        finally:
            sql("TRUNCATE events,stock")
            queue.delete("testos:jobs", "testos:cache")
            recovered = (
                initial.digest() == flow_observer.capture(cfg).digest()
                and queue.exists("testos:jobs", "testos:cache") == 0
            )
            write(dest / "restoration.json", dict(recovered=recovered))
            if not recovered:
                raise ValueError("Recovery unverified")
    from testos_cli import delivery_check

    facts = delivery_check.observe(rule["reference"], payload, 0)
    write(dest / "assessment.json", dict(facts=facts, gate=delivery_check.verdict(facts)))
    write(dest / check_pack.NAME, manifest)
    write(check_pack.file(dest, 1), payload)
    write(
        dest / "capture.json",
        dict(
            stats,
            config_verified=True,
            producer="application_connection" if producer is not None else "container_cli",
            generated_from_profiles=bool(sequence),
            exits=exits,
            recovered=recovered,
            **(
                dict(standby=True, failover_delay_ms=150) if standby else dict(restart_delay_ms=150)
            ),
            reply_delay_ms=250,
            policy=fingerprint(policy),
        ),
    )
    print(json.dumps(dict(samples=stats["samples"], exits=exits, recovered=recovered)))


if __name__ == "__main__":
    if sys.argv[1:] == ["worker"]:
        worker()
    else:
        exercise(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))
