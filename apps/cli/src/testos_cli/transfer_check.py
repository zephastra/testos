"""Match ordered effects per operation against an independent transfer contract."""

from __future__ import annotations

from collections import Counter
from typing import Any

from pydantic import Field, model_validator
from testos_driver_sdk.check_pack import Data

from .business_check import Amount, Key

Row = dict[str, Any]


class Account(Data):
    key: Key
    balance: Amount


class Transfer(Data):
    op: Key
    debit: Key
    credit: Key
    amount: int = Field(gt=0, le=10**12)


class Contract(Data):
    opening: list[Account] = Field(min_length=2, max_length=128)
    transfers: list[Transfer] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def distinct(self) -> Contract:
        accounts = {a.key for a in self.opening}
        if len(accounts) != len(self.opening) or len({t.op for t in self.transfers}) != len(
            self.transfers
        ):
            raise ValueError("Nonunique account or operation")
        for t in self.transfers:
            if t.debit == t.credit or not {t.debit, t.credit} <= accounts:
                raise ValueError("Invalid endpoints")
        return self


class Entry(Data):
    op: Key
    key: Key
    change: Amount


class Observed(Data):
    closed: bool
    before: list[Account] = Field(max_length=256)
    after: list[Account] = Field(max_length=256)
    entries: list[Entry] = Field(max_length=1024)


def compare(contract: Contract, observed: Observed) -> Row:
    if not observed.closed:
        return dict(complete=False)
    start = {a.key: a.balance for a in contract.opening}
    final = start.copy()
    operations = {t.op for t in contract.transfers}
    actual = Counter((e.op, e.key, e.change) for e in observed.entries)
    wanted: Counter[tuple[int, int, int]] = Counter()
    for t in contract.transfers:
        final[t.debit] -= t.amount
        final[t.credit] += t.amount
        wanted[(t.op, t.debit, -t.amount)] += 1
        wanted[(t.op, t.credit, t.amount)] += 1
    missing = wanted - actual
    extra = actual - wanted
    impacted = {op for op, _, _ in (*missing, *extra)}
    before = {a.key: a.balance for a in observed.before}
    after = {a.key: a.balance for a in observed.after}
    return dict(
        complete=True,
        checked=len(operations),
        missing_legs=missing.total(),
        extra_legs=extra.total(),
        unknown_operations=len(impacted - operations),
        first_affected=[i for i, t in enumerate(contract.transfers, 1) if t.op in impacted][:8],
        duplicate_accounts=len(observed.before) + len(observed.after) - len(before) - len(after),
        before_mismatches=sum(before.get(k) != start.get(k) for k in before.keys() | start.keys()),
        after_mismatches=sum(after.get(k) != final.get(k) for k in after.keys() | final.keys()),
        conserved=sum(after.values()) == sum(before.values()),
    )


def consistent(facts: Row) -> bool:
    return facts["conserved"] is True and all(
        facts[key] == 0
        for key in (
            "missing_legs",
            "extra_legs",
            "duplicate_accounts",
            "before_mismatches",
            "after_mismatches",
        )
    )


def observe(reference: Row, candidate: Row, limit: int) -> Row:
    if limit:
        raise ValueError("Use exact amounts")
    return compare(Contract.model_validate(reference), Observed.model_validate(candidate))
