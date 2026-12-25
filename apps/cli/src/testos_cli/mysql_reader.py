"""Local read-only SQL observer. Only the shared host chooses the projection."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .flow_observer import Observer


def connect(cfg: Observer, secret: str) -> Any:
    import pymysql

    return pymysql.connect(
        host="127.0.0.1",
        port=cfg.port,
        database=cfg.database,
        user=cfg.user,
        password=secret,
        charset="utf8mb4",
        connect_timeout=4,
        read_timeout=6,
        write_timeout=4,
        local_infile=False,
        autocommit=True,
    )


def transaction(cur: Any) -> str:
    cur.execute("SET SESSION max_execution_time=4000")
    cur.execute("SET SESSION time_zone='+00:00'")
    cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    cur.execute("START TRANSACTION READ ONLY")
    cur.execute("SHOW GRANTS")
    grants = [row[0] for row in cur.fetchall()]
    if not grants or any(
        not re.match(r"^GRANT (USAGE|SELECT) ON ", g) or "WITH GRANT OPTION" in g for g in grants
    ):
        raise ValueError("Dedicated SELECT-only role required")
    cur.execute("SELECT VERSION()")
    version = cur.fetchone()[0]
    return str(version)


def schema(cfg: Observer) -> str:
    return cfg.database


def check_table(cur: Any, table: str) -> None:
    cur.execute(
        """SELECT ENGINE='InnoDB' FROM information_schema.tables
        WHERE table_schema=DATABASE() AND table_name=%s""",
        (table,),
    )


def primary_key(cur: Any, table: str, schema: str) -> None:
    cur.execute(
        """SELECT k.column_name FROM information_schema.key_column_usage k
    JOIN information_schema.table_constraints t
      ON t.table_schema=k.table_schema AND t.table_name=k.table_name
      AND t.constraint_name=k.constraint_name
    WHERE k.table_schema=%s AND k.table_name=%s AND t.constraint_type='PRIMARY KEY'
    ORDER BY k.ordinal_position""",
        (schema, table),
    )


def projection(query: str) -> str:
    return query
