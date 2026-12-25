"""Bounded reads of operator-approved public fixture tables. No model-supplied SQL."""

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from testos_contracts.form import PUBLIC
from testos_contracts.spa import SpaIntake, SpaSetup

from .local_api import decode

if TYPE_CHECKING:
    from .spa_journal import Stream

Row = dict[str, Any]
Query = Callable[[str], str]
# Only ordinary public tables with scalar primary keys and direct foreign keys.
CATALOG = """
SELECT json_object_agg(c.relname, json_build_object(
  'columns', (SELECT json_object_agg(a.attname,a.atttypid::regtype::text)
    FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped),
  'keys', (SELECT json_agg(json_build_array(k.contype,cardinality(k.conkey),
    col.attname, n.nspname, p.relname, other.attname) ORDER BY col.attname,k.contype)
    FROM pg_constraint k JOIN pg_attribute col ON col.attrelid=c.oid
        AND col.attnum=k.conkey[1]
    LEFT JOIN pg_class p ON p.oid=k.confrelid
    LEFT JOIN pg_namespace n ON n.oid=p.relnamespace
    LEFT JOIN pg_attribute other ON other.attrelid=p.oid AND other.attnum=k.confkey[1]
    WHERE k.conrelid=c.oid AND k.contype IN ('p','f'))
)) FROM pg_class c JOIN pg_namespace ns ON ns.oid=c.relnamespace
WHERE ns.nspname='public' AND c.relkind='r' AND NOT c.relrowsecurity
AND c.relname IN ({names});
"""


def query(sql: Query, statement: str) -> Row:
    raw = sql(
        "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; "
        "SET LOCAL statement_timeout='3000ms'; SET LOCAL search_path=pg_catalog; "
        "SET LOCAL TimeZone='UTC'; SET LOCAL DateStyle='ISO, YMD'; "
        "SET LOCAL IntervalStyle='iso_8601'; SET LOCAL extra_float_digits=3; "
        "SET LOCAL bytea_output='hex'; " + statement + " COMMIT;"
    ).encode()
    if len(raw) > 262144:
        raise ValueError("Fixture snapshot too large")
    return decode(raw)


def valid(name: str) -> bool:
    return bool(re.fullmatch("[A-Za-z][A-Za-z_0-9]{0,47}", name)) and not PUBLIC.search(name)


def catalog_sql(names: list[str]) -> str:
    if not all(valid(name) for name in names):
        raise ValueError("Review table names")
    quoted = ",".join(f"'{name}'" for name in names)
    return CATALOG.format(names=quoted).strip().removesuffix(";")


def checked_catalog(schema: Row, names: list[str], projection: dict[str, list[str]] | None) -> Row:
    if projection is not None and set(projection) != set(names):
        raise ValueError("Every approved table needs an explicit projection")
    if set(schema) != set(names):
        raise ValueError("Missing public table")
    result: Row = {}
    for name in names:
        columns = schema[name]["columns"]
        keys = schema[name]["keys"] or []
        if projection is not None:
            selected = projection[name]
            if len(set(selected)) != len(selected) or not set(selected) <= columns.keys():
                raise ValueError("Duplicate or missing approved column")
            columns = {col: columns[col] for col in selected}
        if (
            not 1 <= len(columns) <= 16
            or not all(valid(col) for col in columns)
            or any(type(t) is not str or not t for t in columns.values())
            or any(size != 1 for _, size, *_ in keys)
        ):
            raise ValueError("Review unsupported or sensitive columns")
        ids = [key[2] for key in keys if key[0] == "p"]
        if len(ids) != 1 or ids[0] not in columns:
            raise ValueError("Need a selected scalar primary key")
        refs = []
        for kind, _, column, ns, other, target in keys:
            if kind == "f":
                if ns != "public" or other not in names or column not in columns:
                    raise ValueError("Relationship outside the reviewed fixture")
                refs.append([column, other, target])
        result[name] = dict(primary=ids[0], columns=columns, references=refs)
    for table in result.values():
        for _, other, target in table["references"]:
            if result[other]["primary"] != target:
                raise ValueError("Expected primary-key reference")
    return result


def expression(column: str, kind: str) -> str:
    """Keep editable text and record IDs native. Everything else is opaque evidence.

    Text output preserves SQL NULL vs JSON null, numeric precision, array bounds and
    ordering. Tag it so a serialized value cannot match a public text field.
    Type names from the catalog are never interpolated into SQL.
    """
    if not valid(column):
        raise ValueError("Invalid projection")
    key = f'"{column}"'
    if kind in {"integer", "bigint", "character varying", "text"}:
        return key
    return f"""json_build_object('pg', {key}::text) AS {key}"""


def snapshot(
    sql: Query, setup: SpaSetup | SpaIntake, projection: dict[str, list[str]] | None = None
) -> tuple[Row, Row]:
    schema, rows, _ = capture(sql, setup, projection, {})
    return schema, rows


def capture(
    sql: Query,
    setup: SpaSetup | SpaIntake,
    projection: dict[str, list[str]] | None,
    streams: dict[str, "Stream"],
) -> tuple[Row, Row, Row]:
    return capture_tables(sql, setup.tables, projection, streams)


def capture_tables(
    sql: Query,
    tables: list[str],
    projection: dict[str, list[str]] | None,
    streams: dict[str, "Stream"],
) -> tuple[Row, Row, Row]:
    """Plan the projection, then read its schema, records and journal at one MVCC snapshot."""
    from .spa_journal import journal_expression, read_streams

    meta = catalog_sql(tables)
    schema = checked_catalog(query(sql, meta + ";"), tables, projection)
    reads = []
    # Identifiers come only from the validated catalog. Never interpolate an observed value.
    for name, table in schema.items():
        columns = ",".join(expression(c, table["columns"][c]) for c in sorted(table["columns"]))
        key = table["primary"]
        reads.append(
            f"""'{name}', (SELECT COALESCE(json_agg(row_to_json(s)),'[]')
              FROM (SELECT {columns} FROM ONLY public."{name}" ORDER BY "{key}" LIMIT 33) s)"""
        )
    batch = query(
        sql,
        "SELECT json_build_object('catalog', ("
        + meta
        + "), 'records', json_build_object("
        + ",".join(reads)
        + "), 'journal', "
        + journal_expression(streams)
        + ");",
    )
    if (
        set(batch) != {"catalog", "records", "journal"}
        or checked_catalog(batch["catalog"], tables, projection) != schema
    ):
        raise ValueError("Storage schema changed during capture")
    rows = batch["records"]
    if set(rows) != set(schema):
        raise ValueError("Incomplete snapshot")
    for name, table in schema.items():
        items = rows[name]
        if not isinstance(items, list) or len(items) > 32:
            raise ValueError("Review fixture size")
        seen = []
        for item in items:
            if not isinstance(item, dict) or item.keys() != table["columns"].keys():
                raise ValueError("Incomplete row")
            pk = item[table["primary"]]
            if pk is None or pk == {"pg": None} or pk in seen:
                raise ValueError("Missing or repeated key")
            seen.append(pk)
            for col, kind in table["columns"].items():
                value = item[col]
                if kind in {"integer", "bigint"}:
                    ok = value is None or type(value) is int
                elif kind in {"character varying", "text"}:
                    ok = value is None or (isinstance(value, str) and len(value) <= 256)
                else:
                    ok = (
                        isinstance(value, dict)
                        and set(value) == {"pg"}
                        and (
                            value["pg"] is None
                            or (isinstance(value["pg"], str) and len(value["pg"]) <= 4096)
                        )
                    )
                if not ok:
                    raise ValueError("Review unsupported sample value")
            for column, other, target in table["references"]:
                if sum(r[target] == item[column] for r in rows[other]) != 1:
                    raise ValueError("Unconfirmed relationship")
    return schema, rows, read_streams(batch["journal"], streams)
