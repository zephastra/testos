"""Closed-window reconciliation of four independent exports on one relative clock."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator
from testos_driver_sdk.check_pack import Data

Row = dict[str, Any]
Millis = Annotated[int, Field(ge=0, le=86_400_000)]
SOURCES = ("database", "message", "cache", "worker")
VIOLATIONS = ("lost", "duplicate", "unexpected", "mismatch", "failed", "late")


class Expected(Data):
    op: int = Field(ge=1, le=2**53 - 1)
    value: int = Field(ge=-(2**53 - 1), le=2**53 - 1)


Broker = Literal["rabbitmq", "kafka"]
Counter = Annotated[int, Field(ge=0, le=2**63 - 1)]


class Retained(Data):
    before: Counter
    after: Counter


class Consumption(Data):
    """One complete, ordered export from a dedicated consumer, including repeated deliveries."""

    closed: bool
    events: list[Expected] = Field(max_length=512)


class Contract(Data):
    operations: list[Expected] = Field(min_length=1, max_length=128)
    deadline_ms: int = Field(ge=1, le=86_400_000)
    retained: list[Broker] = Field(default_factory=list, max_length=2)
    consumers: list[Broker] = Field(default_factory=list, max_length=2)
    ordered: bool = False
    sequential: bool = False
    precedence: list[list[int]] = Field(default_factory=list, max_length=128)

    @model_validator(mode="after")
    def distinct(self) -> Contract:
        if len(set(self.consumers)) != len(self.consumers) or (self.ordered and not self.consumers):
            raise ValueError("Invalid consumer contract")
        if self.precedence and (
            self.sequential
            or len({tuple(pair) for pair in self.precedence}) != len(self.precedence)
            or any(
                len(pair) != 2 or not 1 <= pair[0] < pair[1] <= len(self.operations)
                for pair in self.precedence
            )
        ):
            raise ValueError("Use unique forward step pairs or sequential mode")
        if self.sequential and len(self.operations) < 2:
            raise ValueError("Sequential checks need two or more steps")
        if len(set(self.retained)) != len(self.retained):
            raise ValueError("Duplicate retained broker")
        if len({o.op for o in self.operations}) != len(self.operations):
            raise ValueError("Operation IDs must be unique")
        return self


class Event(Expected):
    at_ms: Millis
    success: bool


class Window(Data):
    closed: bool
    until_ms: Millis
    events: list[Event] = Field(max_length=512)

    @model_validator(mode="after")
    def covered(self) -> Window:
        if any(e.at_ms > self.until_ms for e in self.events):
            raise ValueError("Event outside observation window")
        return self


class Observation(Data):
    database: Window
    message: Window
    cache: Window
    worker: Window
    retained: dict[Broker, Retained] = Field(default_factory=dict)
    consumers: dict[Broker, Consumption] = Field(default_factory=dict)


CONSUMER_ERRORS = ("lost", "duplicate", "unexpected", "mismatch", "out_of_order")


def measure(
    expected: dict[int, int], log: Window | Consumption, deadline: int, *, ordered: bool = False
) -> Row:
    """Count every occurrence, but locate each affected approved operation only once."""
    rank = {key: i for i, key in enumerate(expected, 1)}
    seen: set[int] = set()
    high = 0
    counts = dict.fromkeys(VIOLATIONS if isinstance(log, Window) else CONSUMER_ERRORS, 0)
    positions: dict[str, set[int]] = {}

    def flag(problem: str, op: int) -> None:
        counts[problem] += 1
        if op in rank:
            positions.setdefault(problem, set()).add(rank[op])

    for e in log.events:
        if e.op in seen:
            flag("duplicate", e.op)
        if e.op not in expected:
            flag("unexpected", e.op)
        else:
            if expected[e.op] != e.value:
                flag("mismatch", e.op)
            if ordered and e.op not in seen:
                if rank[e.op] < high:
                    flag("out_of_order", e.op)
                high = max(high, rank[e.op])
        if isinstance(e, Event):
            if not e.success:
                flag("failed", e.op)
            if e.at_ms > deadline:
                flag("late", e.op)
        seen.add(e.op)
    complete = log.closed and (not isinstance(log, Window) or log.until_ms >= deadline)
    if complete:
        for op in expected.keys() - seen:
            flag("lost", op)
    return dict(
        complete=complete,
        observed=len(log.events),
        **(dict(ordered=ordered) if isinstance(log, Consumption) else {}),
        **(dict(positions={k: sorted(v) for k, v in positions.items()}) if positions else {}),
        **dict(counts, lost=counts["lost"] if complete else None),
    )


def consumer_facts(expected: dict[int, int], log: Consumption, ordered: bool) -> Row:
    return measure(expected, log, 0, ordered=ordered)


def sequence(contract: Contract, observed: Observation) -> Row:
    """Strict first visibility across four sources on one clock. Ties prove no order."""
    spans: dict[int, list[int]] = {row.op: [] for row in contract.operations}
    for name in SOURCES:
        seen = set()
        for event in sorted(getattr(observed, name).events, key=lambda e: e.at_ms):
            if event.op in spans and event.op not in seen:
                spans[event.op].append(event.at_ms)
                seen.add(event.op)
    times = list(spans.values())
    overlap = []
    unknown = []
    edges = contract.precedence or [[i, i + 1] for i in range(1, len(times))]
    for step, (left, right) in enumerate(edges, 1 if contract.precedence else 2):
        prior, following = times[left - 1], times[right - 1]
        if len(prior) != len(SOURCES) or len(following) != len(SOURCES):
            unknown.append(step)
        elif max(prior) > min(following):
            overlap.append(step)
        elif max(prior) == min(following):
            unknown.append(step)
    return dict(
        transitions=len(edges),
        early=overlap,
        unresolved=unknown,
        **(dict(edges=edges) if contract.precedence else {}),
    )


def observe(reference: Row, candidate: Row, limit: int) -> Row:
    if limit:
        raise ValueError("Use exact checks")
    contract = Contract.model_validate(reference)
    observed = Observation.model_validate(candidate)
    expected = {o.op: o.value for o in contract.operations}
    results = {
        source: measure(expected, getattr(observed, source), contract.deadline_ms)
        for source in SOURCES
    }
    if set(contract.retained) != set(observed.retained):
        raise ValueError("Broker evidence does not match contract")
    if set(contract.consumers) != set(observed.consumers):
        raise ValueError("Missing or unrequested consumer export")
    consumers = {
        name: consumer_facts(expected, log, contract.ordered)
        for name, log in observed.consumers.items()
    }
    counters = {k: v.model_dump() for k, v in observed.retained.items()}
    return dict(
        **(
            dict(sequence=sequence(contract, observed))
            if contract.sequential or contract.precedence
            else {}
        ),
        **(dict(retained=counters) if counters else {}),
        **(dict(consumers=consumers) if consumers else {}),
        complete=all(r["complete"] for r in (*results.values(), *consumers.values()))
        and all(v["before"] == 0 for v in counters.values()),
        operations=len(expected),
        sources=results,
    )


def verdict(facts: Row) -> str:
    sources = facts.get("sources", {})
    count = facts.get("operations")
    if (
        type(count) is not int
        or not 1 <= count <= 128
        or set(sources) != set(SOURCES)
        or any(
            s.get("complete") is not True
            or any(type(s.get(k)) is not int or s[k] < 0 for k in (*VIOLATIONS, "observed"))
            for s in sources.values()
        )
    ):
        return "INCONCLUSIVE"
    counters = facts.get("retained", {})
    if (
        not isinstance(counters, dict)
        or not set(counters) <= {"rabbitmq", "kafka"}
        or any(
            not isinstance(v, dict)
            or type(v.get("before")) is not int
            or v["before"] != 0
            or type(v.get("after")) is not int
            or v["after"] < 0
            for v in counters.values()
        )
    ):
        return "INCONCLUSIVE"
    logs = facts.get("consumers", {})
    if (
        not isinstance(logs, dict)
        or not set(logs) <= {"rabbitmq", "kafka"}
        or any(
            not isinstance(v, dict)
            or v.get("complete") is not True
            or type(v.get("ordered")) is not bool
            or any(type(v.get(k)) is not int or v[k] < 0 for k in (*CONSUMER_ERRORS, "observed"))
            for v in logs.values()
        )
    ):
        return "INCONCLUSIVE"
    if any(any(v[k] for k in CONSUMER_ERRORS) for v in logs.values()):
        return "BLOCK"
    if any(v["observed"] != count for v in logs.values()):
        return "INCONCLUSIVE"
    if any(v["after"] != count for v in counters.values()):
        return "BLOCK"
    if any(any(s[k] for k in VIOLATIONS) for s in sources.values()):
        return "BLOCK"
    if "sequence" in facts:
        seq = facts["sequence"]
        first, last = 2, count
        if isinstance(seq, dict) and "edges" in seq:
            edges = seq["edges"]
            if (
                not isinstance(edges, list)
                or not 1 <= len(edges) <= 128
                or any(
                    not isinstance(pair, list)
                    or len(pair) != 2
                    or any(type(x) is not int for x in pair)
                    or not 1 <= pair[0] < pair[1] <= count
                    for pair in edges
                )
                or len({tuple(pair) for pair in edges}) != len(edges)
            ):
                return "INCONCLUSIVE"
            first, last = 1, len(edges)
        if (
            not isinstance(seq, dict)
            or type(seq.get("transitions")) is not int
            or seq["transitions"] != last - first + 1
            or count < 2
            or any(
                not isinstance(seq.get(k), list)
                or any(type(i) is not int or not first <= i <= last for i in seq[k])
                for k in ("early", "unresolved")
            )
        ):
            return "INCONCLUSIVE"
        if seq["early"]:
            return "BLOCK"
        if seq["unresolved"]:
            return "INCONCLUSIVE"
    return "PASS" if all(s["observed"] == count for s in sources.values()) else "INCONCLUSIVE"
