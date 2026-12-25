"""Evaluate approved subsets of response records in memory with the local file driver."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from . import data_check, file_checks, local_api
from .project_scan import fingerprint

Row = dict[str, Any]


class ResponseRecords(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    step: int = Field(ge=1, le=8)
    rules: file_checks.Rules
    same_as: int | None = Field(default=None, ge=1, le=7)


def binding(api: local_api.ApiPlan | None, checks: list[ResponseRecords]) -> Row:
    available: dict[int, ResponseRecords] = {}
    if not api:
        raise ValueError("A record check needs GET evidence")
    for item in sorted(checks, key=lambda c: c.step):
        rules = item.rules
        if (
            item.step in available
            or item.step > len(api.steps)
            or rules.kind != "json-records"
            or not rules.unique
        ):
            raise ValueError("Select a unique GET and declare keyed JSON records")
        if item.same_as is not None:
            earlier = available.get(item.same_as)
            if (
                not earlier
                or earlier.rules.columns != rules.columns
                or earlier.rules.unique != rules.unique
            ):
                raise ValueError("Choose an earlier observed set with matching types and keys")
        available[item.step] = item
    return dict(
        version=file_checks.catalog(b"").manifest("json-records").version,
        rules=fingerprint([c.model_dump() for c in checks]),
    )


def check(api: local_api.ApiPlan, checks: list[ResponseRecords], folder: Path) -> Row:
    by_step = {c.step: c for c in checks}
    rows: dict[int, dict[tuple[Any, ...], tuple[Any, ...]]] = {}
    summaries: dict[int, Row] = {}

    def capture(index: int, payload: bytes) -> bool:
        item = by_step.get(index)
        if item is None:
            return True
        # Canonical ordering makes rule key reordering immaterial to diffs and approval.
        columns = dict(sorted(item.rules.columns.items()))
        rules = item.rules.model_copy(update={"columns": columns})
        tests, actual = data_check.observe(payload, rules, folder)
        failed = [i for i, c in enumerate(tests, 1) if not c["passed"]]
        summary: Row = dict(failed_checks=failed)
        summaries[index] = summary
        if failed:
            return False
        rows[index] = actual
        summary["records"] = len(actual)
        if item.same_as is None:
            return True
        delta = data_check.compare(rows[item.same_as], actual)
        summary.update(same_as=item.same_as, difference=delta)
        return not any(delta[k] for k in ("changed", "missing", "unexpected"))

    report = local_api.check(api, check_body=capture)
    for step in report["steps"]:
        if step["step"] in summaries:
            step["records"] = summaries[step["step"]]
    return report
