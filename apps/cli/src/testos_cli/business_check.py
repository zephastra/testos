"""Independent integer state and event reconciliation for approved anonymized projections."""

from typing import Annotated

from pydantic import Field, model_validator
from testos_driver_sdk.check_pack import Data

from .trace_check import Row

Amount = Annotated[int, Field(ge=-(10**15), le=10**15)]
Key = Annotated[int, Field(ge=0, le=10**9)]


class Balance(Data):
    key: Key
    before: Amount
    after: Amount


class Expected(Balance):
    movements: list[Amount] = Field(max_length=64)

    @model_validator(mode="after")
    def balanced(self) -> "Expected":
        if self.after - self.before != sum(self.movements):
            raise ValueError("Independent expectation does not balance")
        return self


class Ledger(Data):
    records: list[Expected] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def distinct(self) -> "Ledger":
        if len({r.key for r in self.records}) != len(self.records):
            raise ValueError("Repeated expected key")
        return self


class Event(Data):
    key: Key
    change: Amount


class Observation(Data):
    closed: bool
    records: list[Balance] = Field(max_length=256)
    events: list[Event] = Field(max_length=8192)


def reconcile(ref: Row, data: Row, limit: int) -> Row:
    expected = Ledger.model_validate(ref)
    actual = Observation.model_validate(data)
    if limit or not actual.closed:
        return {"complete": False}
    keys = {r.key for r in expected.records}
    events: dict[int, list[int]] = {}
    for event in actual.events:
        events.setdefault(event.key, []).append(event.change)
    rows = {r.key: r for r in actual.records}
    differences = []
    for index, r in enumerate(expected.records, 1):
        observed = rows.get(r.key)
        changes = events.get(r.key, [])
        errors = []
        if not observed:
            errors.append("missing_record")
        else:
            if observed.before != r.before:
                errors.append("initial")
            if observed.after != r.after:
                errors.append("final")
            if observed.after - observed.before != sum(changes):
                errors.append("unbalanced")
        if changes != r.movements:
            errors.append("event_sequence")
        if errors:
            differences.append(dict(position=index, reasons=errors))
    return dict(
        complete=True,
        checked=len(keys),
        duplicates=len(actual.records) - len(rows),
        unexpected=len((rows.keys() | events.keys()) - keys),
        mismatches=len(differences),
        first=differences[:8],
    )
