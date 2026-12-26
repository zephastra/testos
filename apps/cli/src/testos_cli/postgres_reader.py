"""Local read-only SQL observer. Only the shared host chooses the projection."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .flow_observer import Observer


def connect(cfg: Observer, secret: str) -> Any:
    import psycopg

    return psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=cfg.port,
        dbname=cfg.database,
        user=cfg.user,
        password=secret,
        connect_timeout=4,
        autocommit=True,
        options="-c default_transaction_read_only=on -c statement_timeout=4000 "
        "-c search_path=pg_catalog,public -c timezone=UTC -c datestyle=ISO,YMD",
    )


def transaction(cur: Any) -> str:
    cur.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    cur.execute("""SELECT current_setting('server_version'), NOT
        (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)
        AND current_setting('transaction_read_only')='on'
        AND NOT EXISTS (SELECT 1 FROM pg_catalog.pg_class c
          JOIN pg_catalog.pg_namespace n ON c.relnamespace=n.oid
          WHERE n.nspname='public' AND c.relkind IN ('r','p','v','f')
          AND (has_table_privilege(c.oid,'INSERT,UPDATE,DELETE,TRUNCATE')
          OR has_any_column_privilege(c.oid,'INSERT,UPDATE')))
        FROM pg_catalog.pg_roles WHERE rolname=current_user""")
    version, safe = cur.fetchone()
    if not safe:
        raise ValueError("Dedicated read-only role required")
    return str(version)


def schema(cfg: Observer) -> str:
    return "public"


def check_table(cur: Any, table: str) -> None:
    cur.execute(
        """SELECT c.relkind='r' AND NOT c.relrowsecurity AND NOT c.relhassubclass
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relname=%s""",
        (table,),
    )


def primary_key(cur: Any, table: str, schema: str) -> None:
    cur.execute(
        """SELECT a.attname FROM pg_catalog.pg_index i
         JOIN pg_catalog.pg_class c ON c.oid=i.indrelid
         JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
         JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum,ord) ON true
         JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.attnum
         WHERE n.nspname='public' AND c.relname=%s AND i.indisprimary
         AND k.ord<=i.indnkeyatts ORDER BY k.ord""",
        (table,),
    )


def projection(query: str) -> str:
    return "SELECT (" + query.removesuffix(";") + ")::text"
