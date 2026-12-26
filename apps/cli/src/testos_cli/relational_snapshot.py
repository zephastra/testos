"""Offline, keyed comparison of explicit text projections from one read-only SQL statement."""

import json
import re
from pathlib import Path
from typing import Any

import typer

from .data_job import digest
from .local_fixture import regular
from .project_scan import fingerprint

FORMAT = "relational-snapshot/1"
ENGINES = ("postgresql", "mysql")
LIMIT = 50000
Row = dict[str, Any]


def identifier(value: str) -> str:
    if not re.fullmatch("[A-Za-z_][A-Za-z_0-9]{0,62}", value):
        raise ValueError("Use a simple, reviewed identifier")
    return value


def statement(engine: str, fields: list[str], *, public_schema: bool = False) -> str:
    if engine not in ENGINES or not 1 <= len(fields) <= 128:
        raise ValueError("Select a database and one to 128 explicit fields")
    selected: dict[str, list[str]] = {}
    for pair in fields:
        table, column = pair.split(".")
        columns = selected.setdefault(identifier(table), [])
        if column in columns or len(columns) >= 32 or len(selected) > 32:
            raise ValueError("Invalid projection")
        columns.append(identifier(column))
    pg = engine == "postgresql"
    obj = "json_build_object" if pg else "JSON_OBJECT"
    array = "json_build_array" if pg else "JSON_ARRAY"
    quote = '"' if pg else chr(96)
    tables = []
    for table, columns in sorted(selected.items()):
        names = ", ".join(f"'{field}'" for field in sorted(columns))
        expressions = []
        for field in sorted(columns):
            ref = f"{quote}{field}{quote}"
            text = f"CAST({ref} AS text)" if pg else f"CAST({ref} AS CHAR CHARACTER SET utf8mb4)"
            expressions.append(f"'{field}', {text}")
        row = f"{obj}({', '.join(expressions)})"
        ref = f"{quote}{table}{quote}"
        if pg and public_schema:
            ref = "ONLY public." + ref
        source = f"SELECT {row} AS item FROM {ref} LIMIT {LIMIT + 1}"
        aggregate = (
            "COALESCE(json_agg(item), '[]'::json)"
            if pg
            else "JSON_EXTRACT(COALESCE(JSON_ARRAYAGG(item), JSON_ARRAY()), '$')"
        )
        rows = f"(SELECT {aggregate} FROM ({source}) AS scoped_rows)"
        tables.append(f"'{table}', {obj}('columns', {array}({names}), 'rows', {rows})")
    projection = ", ".join(tables)
    return f"SELECT {obj}('format','{FORMAT}','engine','{engine}','tables',{obj}({projection}));"


def snapshot_sql(engine: str, column: list[str] = typer.Option(..., "--column")) -> None:
    """Print a read-only query to run with a trusted local role. No database connection."""
    try:
        typer.echo(statement(engine, column))
    except ValueError as exc:
        raise typer.BadParameter("Use postgresql or mysql and simple table.column fields") from exc


def unique(items: list[tuple[str, Any]]) -> Row:
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate property in snapshot")
    return obj


def projection(
    path: Path, sha: str, keys: dict[str, list[str]]
) -> tuple[str, None, dict[str, dict[tuple[object, ...], str]]]:
    regular(path)
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("Large projection")
    raw = path.read_bytes()
    if digest(raw) != sha:
        raise ValueError("Projection changed")
    return parse(raw, keys)


def parse(
    raw: bytes,
    keys: dict[str, list[str]],
    values: dict[str, dict[tuple[object, ...], Row]] | None = None,
    engine: str | None = None,
) -> tuple[str, None, dict[str, dict[tuple[object, ...], str]]]:
    doc = json.loads(raw, object_pairs_hook=unique)
    if (
        not isinstance(doc, dict)
        or set(doc) != {"format", "engine", "tables"}
        or doc["format"] != FORMAT
        or doc["engine"] not in ENGINES
        or (engine is not None and doc["engine"] != engine)
        or not isinstance(doc["tables"], dict)
        or set(doc["tables"]) != set(keys)
    ):
        raise ValueError("Incomplete table scope")
    result: dict[str, dict[tuple[object, ...], str]] = {}
    schema = {}
    total = 0
    for table, fields in keys.items():
        data = doc["tables"][identifier(table)]
        if not isinstance(data, dict) or set(data) != {"columns", "rows"}:
            raise ValueError("Missing columns or rows")
        columns = data["columns"]
        if (
            not isinstance(columns, list)
            or not 1 <= len(columns) <= 32
            or len(set(columns)) != len(columns)
            or not set(fields) <= set(columns)
            or not isinstance(data["rows"], list)
        ):
            raise ValueError("Incomplete column scope")
        schema[table] = sorted(identifier(c) for c in columns)
        result[table] = {}
        if values is not None:
            values[table] = {}
        for row in data["rows"]:
            total += 1
            if (
                total > LIMIT
                or not isinstance(row, dict)
                or row.keys() != set(columns)
                or any(v is not None and not isinstance(v, str) for v in row.values())
            ):
                raise ValueError("Invalid projection row")
            key = tuple(row[f] for f in fields)
            if None in key or key in result[table]:
                raise ValueError("Ambiguous record identifier")
            result[table][key] = fingerprint(row)
            if values is not None:
                values[table][key] = row
    return fingerprint([doc["engine"], schema]), None, result
