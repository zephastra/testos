"""Bounded reads of operator-approved public fixture tables. No model-supplied SQL."""

import re
from collections.abc import Callable
from typing import Any

from testos_contracts.form import PUBLIC
from testos_contracts.spa import SpaSetup

from .local_api import decode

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
        + statement
        + " COMMIT;"
    ).encode()
    if len(raw) > 262144:
        raise ValueError("Fixture snapshot too large")
    return decode(raw)


def valid(name: str) -> bool:
    return bool(re.fullmatch("[A-Za-z][A-Za-z_0-9]{0,47}", name)) and not PUBLIC.search(name)


def catalog(sql: Query, setup: SpaSetup) -> Row:
    names = setup.tables
    if not all(valid(name) for name in names):
        raise ValueError("Review table names")
    quoted = ",".join(f"'{name}'" for name in names)
    schema = query(sql, CATALOG.format(names=quoted))
    if set(schema) != set(names):
        raise ValueError("Missing public table")
    result: Row = {}
    for name in names:
        columns = schema[name]["columns"]
        keys = schema[name]["keys"] or []
        if (
            not 1 <= len(columns) <= 16
            or not all(valid(col) for col in columns)
            or set(columns.values()) - {"integer", "bigint", "character varying", "text"}
            or any(size != 1 for _, size, *_ in keys)
        ):
            raise ValueError("Review unsupported or sensitive columns")
        ids = [key[2] for key in keys if key[0] == "p"]
        if len(ids) != 1 or columns[ids[0]] not in ("integer", "bigint"):
            raise ValueError("Need one integer primary key")
        refs = []
        for kind, _, column, ns, other, target in keys:
            if kind == "f":
                if ns != "public" or other not in names:
                    raise ValueError("Relationship outside the reviewed fixture")
                refs.append([column, other, target])
        result[name] = dict(primary=ids[0], columns=columns, references=refs)
    for table in result.values():
        for _, other, target in table["references"]:
            if result[other]["primary"] != target:
                raise ValueError("Expected primary-key reference")
    return result


def snapshot(sql: Query, setup: SpaSetup) -> tuple[Row, Row]:
    schema = catalog(sql, setup)
    reads = []
    # Identifiers come only from the validated catalog. Never interpolate an observed value.
    for name, table in schema.items():
        columns = ",".join(f'"{c}"' for c in sorted(table["columns"]))
        key = table["primary"]
        reads.append(
            f"""'{name}', (SELECT COALESCE(json_agg(row_to_json(s)),'[]')
              FROM (SELECT {columns} FROM ONLY public."{name}" ORDER BY "{key}" LIMIT 33) s)"""
        )
    rows = query(sql, "SELECT json_build_object(" + ",".join(reads) + ");")
    for name, table in schema.items():
        items = rows[name]
        if len(items) > 32:
            raise ValueError("Review fixture size")
        for item in items:
            if any(
                type(v) is not int and (type(v) is not str or len(v) > 256) for v in item.values()
            ):
                raise ValueError("Review unsupported sample value")
            for column, other, target in table["references"]:
                if sum(r[target] == item[column] for r in rows[other]) != 1:
                    raise ValueError("Unconfirmed relationship")
    return schema, rows
