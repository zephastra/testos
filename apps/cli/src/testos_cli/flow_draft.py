"""Suggest observed operation numbers. Independent expectations stay in the operator console."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer

from . import api_flow, connection, local_api, local_plan
from .local_fixture import Fixture
from .local_retest import read
from .project_scan import fingerprint, scan

Row = dict[str, Any]


def operation(path: str, item: Row, verb: str, details: Row, doc: Row) -> Row:
    if (
        "$ref" in item
        or "$ref" in details
        or details.get("security", doc.get("security"))
        or item.get("servers")
        or details.get("servers")
        or verb not in {"post", "get", "patch", "put", "delete"}
    ):
        raise ValueError("Unsupported operation")
    dynamic = "{id}" in path
    params = item.get("parameters", []) + details.get("parameters", [])
    if dynamic:
        if (
            len(params) != 1
            or params[0]["in"] != "path"
            or params[0]["name"] != "id"
            or params[0]["schema"]["type"] != "integer"
        ):
            raise ValueError("Expected a single numeric ID")
    elif params:
        raise ValueError("No other parameters supported")
    codes = [k for k in details["responses"] if k in ("200", "201")]
    if len(codes) != 1:
        raise ValueError("Need one successful JSON status")

    def fields(part: Row) -> dict[str, str]:
        spec = part["content"]["application/json"]["schema"]
        if spec["type"] != "object" or "$ref" in spec or not spec.get("required"):
            raise ValueError("Use required inline fields")
        return {k: spec["properties"][k]["type"] for k in spec["required"]}

    response = fields(details["responses"][codes[0]])
    local_api.Get.model_validate(
        dict(
            path=path,
            fields=response,
            previous_id="id" if dynamic else None,
            allowed_ids=[1] if dynamic else [],
        )
    )
    body = fields(details["requestBody"]) if "requestBody" in details else {}
    if body and (
        verb in ("delete", "get") or set(body.values()) - {"integer", "boolean", "string"}
    ):
        raise ValueError("Unsupported request")
    if body:
        local_api.Get.model_validate(dict(path="/", fields=body))
    inputs: Row = {}
    if body:
        props = details["requestBody"]["content"]["application/json"]["schema"]["properties"]
        for name in body:
            field = props[name]
            if set(field) - {
                "type",
                "description",
                "title",
                "minimum",
                "maximum",
                "minLength",
                "maxLength",
                "enum",
            }:
                raise ValueError("Unsupported field constraint")
            if not isinstance(field.get("enum", []), list):
                raise ValueError("Invalid enumeration")
            inputs[name] = field
            api_flow.public({name: sample(field, 1)})
    return dict(
        inputs=inputs,
        method=verb.upper(),
        path=path,
        status=int(codes[0]),
        fields=response,
        body=body,
        dynamic=dynamic,
    )


def contract(root: Path) -> tuple[str, list[Row]]:
    paths: list[Path] = []
    scan(root, openapi=paths)
    if len(paths) != 1:
        raise ValueError("Select one public OpenAPI schema")
    doc = local_plan.document(paths[0])
    if not str(doc.get("openapi", "")).startswith("3.") or not isinstance(doc.get("paths"), dict):
        raise ValueError("OpenAPI 3 required")
    choices = []
    for path, item in doc["paths"].items():
        if not isinstance(item, dict):
            continue
        for verb, op in item.items():
            if not isinstance(op, dict):
                continue
            try:
                choices.append(operation(path, item, verb, op, doc))
            except (KeyError, ValueError, TypeError, AttributeError, IndexError):
                continue
            if len(choices) == 32:
                break
        if len(choices) == 32:
            break
    return fingerprint([doc, choices]), choices


def proposal(
    link: connection.Connection, operations: list[int] | None = None, objective: str = "flow"
) -> tuple[Row, Row]:
    if (
        objective != "flow"
        or operations is not None
        and (
            not isinstance(operations, list)
            or not 2 <= len(operations) <= 8
            or any(type(i) is not int or i < 1 for i in operations)
        )
    ):
        raise ValueError("Choose 2 to 8 operation numbers")
    target = link.root / "target.json"
    missing = []
    origin = ""
    if target.exists():
        saved = read(target)
        if saved["connection"] != link.pin:
            raise ValueError("Target changed")
        origin = saved["origin"]
    else:
        missing.append("loopback_origin")
    try:
        sha, options = contract(link.bound_project())
    except ValueError:
        sha, options = "", []
    if not options:
        missing.append("inline_openapi_3")
    if not operations:
        missing.append("choose_ordered_operations")
    ordered: list[Row] = []
    for n in operations or []:
        if n > len(options):
            raise ValueError("Operation was not observed")
        op = options[n - 1]
        if op["dynamic"] and (not ordered or "integer" not in ordered[-1]["fields"].values()):
            raise ValueError("Unbound numeric ID")
        ordered.append(op)
    if ordered and all(o["method"] == "GET" for o in ordered):
        raise ValueError("Use the read-only API objective")
    groups = list(dict.fromkeys(op["path"].split("{")[0].rstrip("/") for op in options))
    catalog = [
        dict(
            index=i,
            method=op["method"],
            route_group=groups.index(op["path"].split("{")[0].rstrip("/")) + 1,
            previous_id=op["dynamic"],
            inputs=sorted(op["body"].values()),
            outputs=sorted(op["fields"].values()),
        )
        for i, op in enumerate(options, 1)
    ]
    return dict(
        objective="flow",
        status="NEEDS_INPUT",
        execution="NOT_RUN",
        release="UNDECIDED",
        missing=missing + ["managed_fixture", "synthetic_inputs", "independent_effects"],
        operations=operations,
        catalog=catalog,
        binding=fingerprint([link.pin, origin, sha, operations]),
        next_step="Choose 2 to 8 observed operation numbers."
        if not operations
        else "Open TestOS-Review to supply the local fixture and confirm independent effects.",
    ), {}


def sample(spec: Row, index: int) -> api_flow.Scalar:
    """Suggest a public input, never an expected result."""
    kind = spec["type"]
    if spec.get("enum"):
        value: api_flow.Scalar = spec["enum"][0]
        return value
    if kind == "integer":
        return int(max(spec.get("minimum", -(10**9)), min(index, spec.get("maximum", 10**9))))
    if kind == "boolean":
        return True
    size = min(64, int(spec.get("maxLength", 64)))
    return ("sample" + str(index)).ljust(min(64, int(spec.get("minLength", 1))), "x")[:size]


def field_value(name: str, spec: Row, index: int) -> api_flow.Scalar:
    from .local_api import TYPES

    kind = spec["type"]
    value: api_flow.Scalar
    default = sample(spec, index)
    if type(default) not in TYPES[kind]:
        raise ValueError("Unsupported type")
    api_flow.public({name: default})
    if kind == "boolean":
        value = typer.confirm(name, default=bool(default))
    elif kind == "integer":
        value = int(typer.prompt(name, type=int, default=default))
        if not spec.get("minimum", -(10**12)) <= value <= spec.get("maximum", 10**12):
            raise ValueError("Input outside the allowed range")
    else:
        value = str(typer.prompt(name, type=str, default=default))
        if not spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", 64):
            raise ValueError("Invalid input length")
    if "enum" in spec and value not in spec["enum"]:
        raise ValueError("Input outside enum")
    return value


def expected_changes(raw: str, types: dict[str, dict[str, str]]) -> list[Row]:
    import shlex

    rows = []
    for entry in raw.split("|"):
        kind, table, *fields = shlex.split(entry)
        values: Row = {}
        for pair in fields:
            k, sep, v = pair.partition("=")
            if not sep or k in values:
                raise ValueError("Expected distinct column=value pairs")
            values[k] = int(v) if "INT" in types[table][k].upper() else v
        rows.append(dict(table=table, change=kind, row=values))
    return rows


def complete_flow(link: connection.Connection, args: Row) -> Row:
    from .project_history import home

    reply, _ = proposal(link, **args)
    if not reply["operations"]:
        raise typer.BadParameter("请让助手先选择 2 到 8 个已发现的接口操作。")
    if "loopback_origin" in reply["missing"]:
        raise ValueError("No reviewed origin or operations")
    origin = read(link.root / "target.json")["origin"]
    sha, options = contract(link.project)
    typer.echo("只允许连接无外部副作用的可丢弃服务。请确认服务正在使用下方副本。")
    folders = home(link.project) / "fixtures"
    candidates = (
        sorted(x.name for x in folders.iterdir() if x.is_dir() and len(x.name) == 32)
        if folders.exists()
        else []
    )
    if not candidates:
        typer.echo("请先用 fixture-copy 建立数据库副本，并让本机服务连接到副本。")
        raise typer.BadParameter("未找到受管数据库副本。")
    for i, name in enumerate(candidates, 1):
        typer.echo(f"{i}. {folders / name}")
    idx = typer.prompt("选择副本", type=int) if len(candidates) > 1 else 1
    if not 1 <= idx <= len(candidates):
        raise ValueError("Unknown fixture")
    key = candidates[idx - 1]
    fixture = Fixture(link.project, key)
    columns = api_flow.schema(fixture)
    types = api_flow.column_types(fixture, columns)
    typer.echo(f"核验范围  {types}\n主键  {columns}")
    typer.echo(
        "请按独立业务要求输入变更类型、表名和键值。支持 insert、update、delete。多表用 | 分开。"
    )
    watch = typer.prompt("监测不应变动的项目子目录（- 跳过）", default="-")
    steps: list[Row] = []
    last_id = None
    for index, n in enumerate(reply["operations"], 1):
        op = options[n - 1]
        typer.echo(f"{index}. {op['method']} {origin}{op['path']} → {op['status']}")
        check = dict(path=op["path"], fields=op["fields"], status=op["status"])
        if op["dynamic"]:
            fields = [name for name, k in steps[-1]["check"]["fields"].items() if k == "integer"]
            field = (
                fields[0]
                if len(fields) == 1
                else typer.prompt(f"上一步的编号字段  {fields}", type=str)
            )
            if field not in fields:
                raise ValueError("Unavailable field")
            last_id = typer.prompt("唯一允许的记录编号", type=int, default=last_id)
            check.update(previous_id=field, allowed_ids=[last_id])
        body = {k: field_value(k, v, index) for k, v in op["inputs"].items()}
        effects = []
        if op["method"] != "GET":
            effects = expected_changes(typer.prompt("预期变更  操作 表名 主键=值 列=值"), types)
        steps.append(dict(method=op["method"], body=body, check=check, effects=effects))
    flow = api_flow.Flow.model_validate(
        dict(
            origin=origin,
            steps=steps,
            fixture=key,
            watch=None if watch == "-" else watch,
            contract=sha,
        )
    )
    api_flow.bind(link.project, flow)
    return dict(format="agent-plan/2", flow=flow.model_dump(mode="json"))
