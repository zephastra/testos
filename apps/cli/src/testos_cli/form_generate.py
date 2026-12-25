"""Draft bounded operations from a pinned, read-only discovery. No browser or model."""

import re
from typing import Any

from testos_contracts.form import RecordExpectations
from testos_contracts.form_shape import Binding, FormShape, Move

Row = dict[str, Any]
STAGES = ("create", "update", "delete")


def samples(item: Row, through: str, records: int, *, updates: int = 1) -> list[Move]:
    """Use legal boundary values. Never infer deletion from which forms were observed."""
    if through not in STAGES or type(records) is not int or records not in (1, 2):
        raise ValueError("Choose a last operation and one or two new records")
    if type(updates) is not int or not 1 <= updates <= 4 or (through == "create" and updates != 1):
        raise ValueError("Choose a bounded update count for an update or delete plan")
    binding = Binding.model_validate(item["scope"]["rule"])
    moves: list[Move] = []
    last: dict[int, int] = {}
    stages = ["create"]
    if through != "create":
        stages.extend(["update"] * updates)
    if through == "delete":
        stages.append("delete")
    if len(stages) * records > 6:
        raise ValueError("At most six operations per plan")
    if not set(stages).issubset(binding.pages):
        raise ValueError("Unregistered action")
    shapes = {op: FormShape.model_validate(item["forms"][op]).fields for op in set(stages)}
    allowed = {
        op: fields[binding.column].boundaries() for op, fields in shapes.items() if op != "delete"
    }
    for round_index, operation in enumerate(stages):
        fields = shapes[operation]
        chosen: set[int] = set()
        for slot in range(1, records + 1):
            value = None
            if not fields[binding.key].accepts(item["first"] + slot - 1):
                raise ValueError("The next record is outside the allowed key range")
            if operation != "delete":
                legal = [v for v in allowed[operation] if v != last.get(slot)]
                # An update with a single allowed value forces a different starting point.
                if operation == "create" and "update" in allowed:
                    legal = [v for v in legal if any(u != v for u in allowed["update"])]
                if not legal:
                    raise ValueError("No distinct sample within the observed limits")
                distinct = [v for v in legal if v not in chosen] or legal
                value = distinct[0] if (round_index + slot) % 2 else distinct[-1]
                chosen.add(value)
                last[slot] = value
            moves.append(Move.model_validate(dict(operation=operation, slot=slot, value=value)))
    return moves


def expectation_template(item: Row, moves: list[Move], revision: int) -> Row:
    """Only known inputs and bindings. Leave every independent postcondition blank."""
    binding = Binding.model_validate(item["scope"]["rule"])
    return dict(
        source=binding.source,
        role=binding.role,
        table=binding.table,
        key=binding.key,
        column=binding.column,
        revision=revision,
        result_table=None,
        key_index=None,
        value_index=None,
        api_rows=None,
        api_key=None,
        api_value=None,
        steps=[
            dict(operation=m.operation, slot=m.slot, input=m.value, status=None, expected=None)
            for m in moves
        ],
    )


def review(
    item: Row, moves: list[Move], expected: str, page_rows: str, api_rows: str, revision: int
) -> tuple[Row, RecordExpectations | None]:
    """Never assume that submitting a number means storing the same number."""
    binding = Binding.model_validate(item["scope"]["rule"])
    needed = []
    values = [m.value for m in moves if m.operation != "delete"]
    if not expected:
        needed.append(
            dict(
                option="--expected",
                question="保存值与输入相同填 same，否则按顺序填预期整数，用逗号隔开。",
            )
        )
    if not page_rows:
        needed.append(
            dict(
                option="--page-rows",
                question="结果页完整明细表的 ID、键列和数值列是什么？列号从 0 开始，用冒号分隔。",
            )
        )
    if not api_rows:
        needed.append(
            dict(
                option="--api-rows",
                question="接口中完整明细的数组路径、键字段和值字段是什么？用冒号分隔。",
            )
        )
    draft: Row = dict(
        status="NEEDS_REVIEW",
        execution="NOT_RUN",
        release="UNDECIDED",
        source=binding.source,
        role=binding.role,
        revision=revision,
        actions=[m.model_dump() for m in moves],
        questions=needed,
    )
    if expected and expected != "same":
        parts = expected.split(",")
        if len(parts) != len(values) or not all(
            re.fullmatch(r"-?(0|[1-9][0-9]{0,9})", v) for v in parts
        ):
            raise ValueError("One reviewed value per create or update")
        values = [int(v) for v in parts]
    if needed:
        return draft, None
    table, key_index, value_index = page_rows.split(":")
    array, key, value = api_rows.split(":")
    if not re.fullmatch("[0-9]{1,2}", key_index) or not re.fullmatch("[0-9]{1,2}", value_index):
        raise ValueError("Expected two column indices")
    stored = iter(values)
    template = expectation_template(item, moves, revision)
    template.update(
        result_table=table,
        key_index=int(key_index),
        value_index=int(value_index),
        api_rows=array.split("."),
        api_key=key,
        api_value=value,
    )
    for change in template["steps"]:
        change["status"] = 200
        if change["operation"] != "delete":
            change["expected"] = next(stored)
    return draft, RecordExpectations.model_validate(template)
