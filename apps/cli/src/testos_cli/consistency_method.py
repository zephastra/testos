from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import api_flow, state_check

if TYPE_CHECKING:
    from .managed_sequence import Action, State

from . import flow_observer as remote
from .state_check import Fields

Row = dict[str, Any]


def mismatch_positions(
    old: State, new: State, e: api_flow.Effect, columns: list[str], key: tuple[object, ...]
) -> list[int]:
    image = old if e.change == "delete" else new
    observed = image.values(e, columns, key)
    expected = old.values(e, columns, key).copy() if e.change == "update" else {}
    expected.update(e.row)
    if not expected.keys() <= observed.keys():
        raise ValueError("Incomplete projection")
    # Positions refer to sorted projected names. Never copy row keys, names or values.
    return [
        i
        for i, k in enumerate(sorted(observed), 1)
        if k in expected and state_check.typed(observed[k]) != state_check.typed(expected[k])
    ]


def identity(e: api_flow.Effect, fields: Fields, server: bool) -> tuple[object, ...]:
    return tuple(e.row[k] if server else state_check.typed(e.row[k]) for k in fields[e.table])


def compare(step: Action, keys: Fields, old: State, new: State) -> tuple[bool, list[Row]]:
    # Check exact changed key sets as well as independently supplied field values.
    results = []
    ok = True
    for i, table in enumerate(keys, 1):
        left, right = old.rows[table], new.rows[table]
        expected = {
            identity(e, keys, isinstance(old.raw, remote.Image)): e
            for e in step.effects
            if e.table == table
        }
        changed = {k for k in left.keys() | right.keys() if left.get(k) != right.get(k)}
        if not expected and not changed:
            continue
        wrong_direction = 0
        fields: set[int] = set()
        for key in changed & expected.keys():
            e = expected[key]
            direction = "insert" if key not in left else "delete" if key not in right else "update"
            if direction != e.change:
                wrong_direction += 1
            else:
                fields.update(mismatch_positions(old, new, e, keys[table], key))
        passed = changed == expected.keys() and not wrong_direction and not fields
        ok &= passed
        results.append(
            dict(
                table=i,
                matched=passed,
                missing_effects=len(expected.keys() - changed),
                unexpected_effects=len(changed - expected.keys()),
                wrong_operation=wrong_direction,
                mismatched_columns=sorted(fields),
                **state_check.differences(left, right),
            )
        )
    return ok, results
