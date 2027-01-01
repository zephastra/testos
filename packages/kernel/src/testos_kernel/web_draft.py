"""Bind flat JSON by distinct synthetic inputs. Keep all observed values in memory."""

from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import TypeAdapter
from testos_contracts.web_flow import Name

from .web_exercise import Stop
from .web_json import decode, projection, scalar

Row = dict[str, Any]
Values = list[tuple[str, str]]


def bind(payload: bytes, values: Values) -> list[str]:
    body = decode(payload)
    fields = projection(body)
    if len(fields) != len(values) or set(fields) != set(body) or len(set(values)) != len(values):
        raise Stop("ambiguous_fields")
    names = []
    for value in values:
        found = [k for k, v in fields.items() if v == value]
        if len(found) != 1:
            raise Stop("unexpected_field")
        try:
            names.append(TypeAdapter(Name).validate_python(found[0]))
        except ValueError:
            raise Stop("unsupported_field") from None
    return names


def differences(actual: Values, expected: Values, numeric: list[int]) -> list[int]:
    if not expected or len(actual) != len(expected):
        raise Stop("incomplete_projection")
    bad = []
    for i, (a, e) in enumerate(zip(actual, expected, strict=True), 1):
        if i in numeric:
            try:
                n, m = Decimal(a[1]), Decimal(e[1])
                if n.is_finite() and m.is_finite() and n == m:
                    continue
            except InvalidOperation:
                pass
        elif a == e:
            continue
        bad.append(i)
    return bad


def listed(data: Row, names: list[str]) -> Values:
    if any(k not in data for k in names):
        raise Stop("missing_response_fields")
    return [scalar(data[k]) for k in names]


def verdict(row: Row) -> str:
    if row.get("mode") != "execute":
        return "NOT_RUN"
    checks = row["checks"]
    if any(
        c.get("identity")
        and c.get("present")
        and c.get("reopened")
        and (c.get("api_differences") or c.get("form_differences"))
        and c["action"] in row["acknowledged"]
        for c in checks
    ):
        return "BLOCK"
    actions = ["create", "update", "delete"]
    if (
        row["stop"]
        or row["cleanup"] != "ABSENCE_VERIFIED"
        or row["sent"] != actions
        or row["acknowledged"] != actions
        or row.get("login") != "CONFIRMED"
        or row["incidents"]
        or row.get("recovery")
        or not row.get("baseline_absent")
        or [c["action"] for c in checks] != actions
    ):
        return "INCONCLUSIVE"
    for c in checks:
        if not c.get("fresh") or not c.get("query") or not c.get("identity"):
            return "INCONCLUSIVE"
        if c["action"] == "delete":
            if c.get("present") is not False:
                return "INCONCLUSIVE"
        elif (
            not c.get("reopened")
            or not c.get("present")
            or not row.get("fields")
            or c.get("fields") != row["fields"]
            or c.get("api_differences") != []
            or c.get("form_differences") != []
        ):
            return "INCONCLUSIVE"
    return "PASS"
