"""Local delivery setup hints and reviewed rule creation. No queries or grants."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import typer
from testos_driver_sdk.check_pack import CheckPack

from . import async_observation, check_pack, delivery_draft, live_delivery
from .delivery_check import Contract
from .local_retest import write
from .project_scan import fingerprint
from .state_check import ERRORS

Row = dict[str, Any]

# Public library names only. Never export manifest text or assume an endpoint exists.
HINTS = {
    "postgresql_live_projection": {"pg", "postgresql", "psycopg", "psycopg2", "asyncpg"},
    "mysql_live_projection": {"mysql2", "pymysql", "mysqlclient"},
    "redis_observer": {"ioredis", "redis", "redis-py", "jedis"},
    "rabbitmq_observer": {"amqplib", "pika", "aio-pika", "amqp-client"},
    "kafka_observer": {"kafkajs", "kafka-clients", "kafka-python", "confluent-kafka", "aiokafka"},
}


def expectation(root: Path) -> tuple[list[list[int]], int, str]:
    """Use only local independent expectations, never the observed sample."""
    queue = async_observation.configured(root, "queue")
    cache = async_observation.configured(root, "eventual")
    if (
        cache.initial != "[]"
        or not cache.expected
        or queue.deadline_ms != cache.deadline_ms
        or not 1000 <= queue.deadline_ms <= 10000
        or queue.limit_ms != queue.deadline_ms
    ):
        raise ValueError("Review matching independent profiles")
    values = live_delivery.redis_rows([], cache.expected.encode())["cache"]
    if not 1 <= len(values) <= 8 or [str(v.op) for v in values] != queue.submitted:
        raise ValueError("Check operation identities and order")
    return (
        [[v.op, v.value] for v in values],
        queue.deadline_ms,
        fingerprint([queue.model_dump(), cache.model_dump()]),
    )


def compose_hints(root: Path) -> list[str]:
    """Bounded advisory image hints only. Never resolve variables, includes or credentials."""
    images = {
        "postgres": "postgresql_live_projection",
        "mysql": "mysql_live_projection",
        "redis": "redis_observer",
        "rabbitmq": "rabbitmq_observer",
        "apache/kafka": "kafka_observer",
    }
    seen = set()
    for name in ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"):
        path = root / name
        try:
            if not path.is_file() or path.resolve() != path or path.is_symlink():
                continue
            with path.open("rb") as stream:
                raw = stream.read(262145)
            if len(raw) > 262144:
                continue
            for line in raw.decode("utf-8-sig").splitlines():
                match = re.fullmatch(
                    r"""\s+image:\s+['"]?([a-z/]+)(?::[\w.-]+)?['"]?\s*(?:#.*)?""", line
                )
                if match and match[1] in images:
                    seen.add(images[match[1]])
        except (OSError, UnicodeError, RuntimeError):
            continue
    return sorted(seen)


def document(ref: Contract) -> Row:
    rule = dict(method="delivery_trace", limit=0, reference=ref.model_dump(exclude_defaults=True))
    doc = dict(format="testos-checks/1", checks=[rule])
    CheckPack.model_validate(doc)
    return doc


def readiness(
    root: Path, tools: list[str], entries: list[Row], pack: Row, *, link_pin: str = ""
) -> Row:
    """Only describe registered observers and already-bound profiles."""
    table = {e["id"]: e for e in entries if e["kind"] == "observer"}
    selected = [c["index"] for c in pack.get("checks", []) if c["method"] == "delivery_trace"]
    sql = [key for key in HINTS if key.endswith("_projection")]
    active = [key for key in sql if table.get(key, {}).get("configured")]
    images = compose_hints(root)
    proposed = [key for key in sql if HINTS[key].intersection(tools) or key in images]
    chosen = active or proposed
    systems = []
    missing: list[str] = []
    if not active:
        missing.append("setup-observer")
    for key, dependencies in HINTS.items():
        entry = table.get(key)
        hints = sorted(dependencies.intersection(tools))
        if not entry or not (
            entry["configured"] or hints or key in images or (selected and key == "redis_observer")
        ):
            continue
        systems.append(
            dict(
                observer=key,
                compose_hint=key in images,
                hints=hints,
                configured=entry["configured"],
                installation=entry["installation"],
                version=entry["version"],
            )
        )
        if key in [*chosen, "redis_observer"] and entry["installation"] != "active":
            missing.append("review_plugin:" + key)
    if not selected and not systems:
        return {}
    for mode in ("queue", "eventual"):
        if not async_observation.present(root, mode):
            missing.append("setup-redis:" + mode)
    if not selected:
        missing.append(
            "review_existing_pack" if (root / check_pack.NAME).exists() else "delivery-plan"
        )
    elif not missing:
        try:
            delivery_draft.inputs(root)
        except ERRORS:
            missing.append("review_two_sql_projections")
    reuse = False
    preview: Row = {}
    if not selected and "delivery-plan" in missing:
        try:
            rows, deadline, source = expectation(root)
            ref = Contract.model_validate(
                dict(operations=[dict(op=i, value=v) for i, v in rows], deadline_ms=deadline)
            )
            reuse = True
            if link_pin:
                preview = dict(
                    method="delivery_trace",
                    operations=len(rows),
                    review="delivery-plan --project . --from-profiles",
                    execution="NOT_RUN",
                    draft_id=fingerprint(["draft/1", link_pin, document(ref), source]),
                    options=["sequential", "precedence"] if len(rows) > 1 else [],
                    excludes=["consumer_exports", "retained_counts", "ordering"],
                )
        except ERRORS:
            pass
    rules = []
    if selected:
        try:
            manifest = check_pack.manifest(root)
            for index in selected:
                ref = Contract.model_validate(manifest.checks[index - 1].reference)
                gaps = []
                if not 1000 <= ref.deadline_ms <= 10000 or len(ref.operations) > 8:
                    gaps.append("offline_only")
                for broker in ref.retained:
                    row = table.get(broker + "_observer", {})
                    if row.get("installation") != "active" or not row.get("configured"):
                        gaps.append("setup-broker:" + broker)
                rule = dict(index=index, missing=gaps, exports=ref.consumers)
                if ref.handoffs:
                    rule["handoffs"] = [edge.model_dump() for edge in ref.handoffs]
                rules.append(rule)
        except (IndexError, *ERRORS):
            missing.append("review_existing_pack")
    return dict(
        observers=systems,
        draft=preview,
        reusable_expectations=reuse,
        checks=rules,
        missing=missing,
        execution="NOT_RUN",
        runtime_verified=False,
        next_step=missing[0]
        if missing
        else next((gap for row in rules for gap in row["missing"]), "review_mapping"),
    )


def delivery_plan(
    connection: Path | None = typer.Option(None, "--connection"),
    project: Path | None = None,
    operations: str = typer.Option("", help="Public synthetic [id,value] pairs as JSON"),
    deadline_ms: int | None = typer.Option(None, min=1000, max=10000),
    from_profiles: bool = False,
    sequential: bool = False,
    precedence: str = typer.Option("", help="JSON pairs of 1-based step positions"),
    handoffs: str = typer.Option(
        "", help="JSON array of source, target and max_lag_ms rules on one clock"
    ),
    retained: str = "",
    consumers: str = "",
    ordered: bool = False,
    approve: str = "",
) -> None:
    """Preview a new standalone rule from independent expectations. Never overwrite a pack."""
    from .connection import selected

    try:
        if not connection and not project:
            raise ValueError("Specify a linked project or connection")
        link = selected(connection, project)
        root = link.bound_project()
        target = root / check_pack.NAME
        if (
            target.exists()
            or target.is_symlink()
            or len(operations) > 1024
            or len(precedence) > 4096
            or len(handoffs) > 1024
        ):
            raise ValueError("Use a fresh pack")
        source = None
        if from_profiles:
            if operations or deadline_ms is not None:
                raise ValueError("Choose one independent source")
            rows, deadline_ms, source = expectation(root)
        else:
            rows = json.loads(operations)
        if (
            not isinstance(rows, list)
            or not 1 <= len(rows) <= 8
            or not all(isinstance(r, list) and len(r) == 2 for r in rows)
        ):
            raise ValueError("Expected 1 to 8 pairs")
        ref = Contract.model_validate(
            dict(
                operations=[dict(op=i, value=v) for i, v in rows],
                deadline_ms=deadline_ms,
                sequential=sequential,
                precedence=json.loads(precedence) if precedence else [],
                handoffs=json.loads(handoffs) if handoffs else [],
                retained=retained.split(",") if retained else [],
                consumers=consumers.split(",") if consumers else [],
                ordered=ordered,
            )
        )
        doc = document(ref)
        pin = fingerprint([link.pin, str(target), doc, source])
        if approve:
            if approve != pin:
                raise ValueError("Changed plan")
            write(target, doc)
        typer.echo(
            json.dumps(
                dict(
                    status="CREATED" if approve else "PREVIEW",
                    digest=pin,
                    **(
                        dict(draft_id=fingerprint(["draft/1", link.pin, doc, source]))
                        if source
                        else {}
                    ),
                    destination=str(target),
                    plan=doc,
                    execution="NOT_RUN",
                )
            )
        )
    except ERRORS:
        raise typer.BadParameter(
            "Review public pairs, deadline, handoffs, sources and new pack path"
        ) from None
