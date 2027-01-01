"""Strict JSON projections for a browser form. No page or business vocabulary."""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from testos_contracts.web_flow import KEY

from .web_exercise import Stop

Row = dict[str, Any]


def decode(data: bytes, *, limit: int = 65536) -> Row:
    def distinct(pairs: list[tuple[str, Any]]) -> Row:
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    def invalid(_: str) -> None:
        raise ValueError

    try:
        if len(data) > limit:
            raise ValueError
        raw = json.loads(
            data.decode("utf8"),
            object_pairs_hook=distinct,
            parse_constant=invalid,
            parse_float=Decimal,
        )
        if not isinstance(raw, dict):
            raise ValueError
        return raw
    except (RecursionError, ValueError, InvalidOperation):
        raise Stop("invalid_json_response") from None


def key_of(data: Row, name: str) -> str:
    value = data.get(name)
    if type(value) not in (int, str) or not re.fullmatch(KEY, str(value)):
        raise Stop("missing_response_identity")
    return str(value)


def scalar(value: Any) -> tuple[str, str]:
    if type(value) is bool:
        return ("bool", str(value))
    if isinstance(value, (int, Decimal)):
        return ("number", str(value))
    if isinstance(value, str) and len(value) <= 8192:
        return ("text", value)
    raise Stop("unsupported_json_value")


def projection(data: Row) -> dict[str, tuple[str, str]]:
    """Map nested objects and ordered arrays to unambiguous field names."""
    result: dict[str, tuple[str, str]] = {}

    def visit(obj: Any, path: str) -> None:
        if len(path) > 80 or len(result) >= 128:
            raise Stop("payload_limit")
        if isinstance(obj, dict):
            if not obj:
                raise Stop("empty_object")
            for key, value in obj.items():
                if (
                    not key
                    or not (key[0].isalpha() or key[0] == "_")
                    or not all(c.isalpha() or c in "_-0123456789" for c in key)
                ):
                    raise Stop("ambiguous_json_field")
                visit(value, (path + "." if path else "") + key)
        elif isinstance(obj, list):
            if not obj:
                raise Stop("empty_array")
            for index, value in enumerate(obj):
                visit(value, f"{path}[{index}]")
        else:
            result[path] = scalar(obj)

    visit(data, "")
    return result


def matches(data: bytes, fields: dict[str, tuple[str, str]]) -> bool:
    try:
        received = projection(decode(data))
        if received.keys() != fields.keys():
            return False
        for key, (kind, text) in received.items():
            expected_kind, expected = fields[key]
            if kind != expected_kind:
                return False
            if kind == "number":
                if Decimal(text) != Decimal(expected):
                    return False
            elif text != expected:
                return False
        return bool(received)
    except (Stop, InvalidOperation, ValueError, RecursionError):
        return False
