"""Generate candidate request bodies offline. Never load a project schema into a network client."""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path
from typing import Any

import typer

from . import api_flow, flow_draft
from .capability_catalog import registry
from .project_scan import PRIVATE, fingerprint

Row = dict[str, Any]


def generate(op: Row, limit: int) -> list[Row]:
    # Reconstruct only a bounded inline body. Ignore servers, hooks, examples, and references.
    import schemathesis as st
    from hypothesis import HealthCheck, Phase, given, settings

    if version("schemathesis").split(".")[0] != "4" or not 1 <= limit <= 12:
        raise ValueError("Unsupported engine or sample count")
    props: Row = {}
    for key, source in op["inputs"].items():
        kind = source["type"]
        prop: Row = dict(type=kind)
        if kind == "integer":
            lo, hi = source.get("minimum", -1000), source.get("maximum", 1000)
            if type(lo) is not int or type(hi) is not int or not -(10**12) <= lo <= hi <= 10**12:
                raise ValueError("Invalid bounds")
            prop.update(minimum=lo, maximum=hi)
        elif kind == "string":
            lo, hi = source.get("minLength", 1), source.get("maxLength", 32)
            if type(lo) is not int or type(hi) is not int or not 0 <= lo <= hi <= 64:
                raise ValueError("Invalid length")
            prop.update(minLength=lo, maxLength=hi)
            if "enum" not in source:
                prop["pattern"] = f"^[a-zA-Z0-9]{{{lo},{hi}}}$"
        elif kind != "boolean":
            raise ValueError("Unsupported input type")
        if "enum" in source:
            values = source["enum"]
            if not 1 <= len(values) <= 32:
                raise ValueError("Invalid enum")
            for v in values:
                api_flow.public({key: v})
                if type(v) is not {"string": str, "integer": int, "boolean": bool}[kind]:
                    raise ValueError("Invalid enum type")
            prop["enum"] = values
        props[key] = prop
    if not props or len(props) > 24:
        raise ValueError("No bounded input")
    body = dict(type="object", additionalProperties=False, required=list(props), properties=props)
    req = dict(required=True, content={"application/json": {"schema": body}})
    endpoint = dict(requestBody=req, responses={"200": {"description": "Unused"}})
    document = dict(
        openapi="3.0.3",
        info=dict(title="Local", version="1"),
        paths={"/sample": {"post": endpoint}},
    )
    schema = st.openapi.from_dict(document)
    strategy = schema["/sample"]["POST"].as_strategy(generation_mode=st.GenerationMode.POSITIVE)
    results: list[Row] = []

    bounded = settings(
        max_examples=limit,
        derandomize=True,
        database=None,
        deadline=None,
        phases=[Phase.generate],
        suppress_health_check=[HealthCheck.too_slow],
    )

    def collect(case: Any) -> None:
        values = case.body
        if not isinstance(values, dict) or values.keys() != props.keys():
            return
        try:
            api_flow.public(values)
        except ValueError:
            return
        if PRIVATE.search(json.dumps(values)) or values in results:
            return
        for k, v in values.items():
            rule = props[k]
            if type(v) is not {"string": str, "integer": int, "boolean": bool}[rule["type"]]:
                return
            if "enum" in rule and v not in rule["enum"]:
                return
            if type(v) is int and not rule["minimum"] <= v <= rule["maximum"]:
                return
            if isinstance(v, str) and not rule["minLength"] <= len(v) <= rule["maxLength"]:
                return
        results.append(values)

    bounded(given(strategy)(collect))()
    if not results:
        raise ValueError("No supported sample")
    return results[:limit]


def schema_samples(
    operation: int = typer.Option(..., min=1, max=32),
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    limit: int = typer.Option(4, min=1, max=12),
) -> None:
    """Generate public synthetic input candidates only. Never submit a request."""
    try:
        doc, ops = flow_draft.contract(project.resolve(strict=True))
        op = ops[operation - 1]
        provider = registry().resolve("schemathesis_samples", "method")
        samples = provider(op, limit)
        typer.echo(
            json.dumps(
                dict(
                    execution="NOT_RUN",
                    release="UNDECIDED",
                    engine=version("schemathesis"),
                    contract=doc,
                    operation=operation,
                    method=op["method"],
                    path=op["path"],
                    samples=samples,
                    digest=fingerprint(samples),
                )
            )
        )
    except Exception:
        raise typer.BadParameter(
            "Use Schemathesis 4 and a supported public request body."
        ) from None
