"""Independent single-record lifecycle. The agent never supplies the verdict or row key."""

from dataclasses import dataclass, field
from typing import Any

from testos_contracts.web_exercise import Decision

Row = dict[str, Any]
Rows = list[tuple[int, str]]
ORDER = ("create", "update", "delete")
ACCEPTED = (200, 201, 204, 302, 303)


class Stop(Exception):
    """Fixed reason codes only."""


@dataclass
class Lifecycle:
    nonce: str
    key: int | None = None
    current: str = ""
    draft: str = ""
    previous: str = ""
    effects: list[str] = field(default_factory=list)
    checks: list[Row] = field(default_factory=list)

    @property
    def next(self) -> str:
        n = len(self.effects)
        if len(self.checks) < n:
            return "check"
        return ORDER[n] if n < 3 else "done"

    def consistent(self, rows: Rows) -> bool:
        return rows == ([(self.key, self.current)] if self.current else [])

    def prepare(self, decision: Decision, rows: Rows) -> None:
        if not self.consistent(rows):
            raise Stop("record_changed")
        self.intent(decision)

    def intent(self, decision: Decision) -> None:
        if decision.op == "stop":
            raise Stop("agent_stopped")
        if self.next == "check":
            if decision.op != "check":
                raise Stop("reload_required")
            return
        if decision.op == "check" or self.next == "done":
            raise Stop("unexpected_check")
        if self.next == "delete" and decision.op not in ("click", "wait"):
            raise Stop("unexpected_sample")
        if decision.sample:
            candidate = f"TestOS{self.nonce}-{decision.sample}"
            if self.current and (self.current in candidate or candidate in self.current):
                raise Stop("distinct_sample_required")
            self.draft = candidate
        if decision.effect and (
            decision.effect != self.next or (self.next != "delete" and not self.draft)
        ):
            raise Stop("unexpected_write")

    def committed(self, action: str, rows: Rows) -> None:
        if action != self.next or action not in ORDER:
            raise Stop("unexpected_write")
        if action == "create" and len(rows) == 1 and type(rows[0][0]) is int and rows[0][0] > 0:
            self.key = rows[0][0]
        if action == "delete":
            matches = not rows
        else:
            matches = bool(self.draft and self.key and rows == [(self.key, self.draft)])
        if not matches:
            raise Stop("storage_mismatch")
        self.advance(action)

    def advance(self, action: str) -> None:
        if action != self.next or action not in ORDER:
            raise Stop("unexpected_write")
        self.previous, self.current, self.draft = self.current, self.draft, ""
        self.effects.append(action)

    def checked(self, visible: bool, stale: bool, rows: Rows) -> None:
        if self.next != "check":
            raise Stop("unexpected_check")
        facts = dict(
            action=self.effects[-1],
            storage=self.consistent(rows),
            display=visible == bool(self.current) and not stale,
        )
        self.checks.append(facts)
        if not facts["storage"] or not facts["display"]:
            raise Stop("readback_mismatch")


def verdict(record: Row) -> str:
    if record["stop"] in ("storage_mismatch", "readback_mismatch"):
        return "BLOCK"
    expected = [dict(action=k, storage=True, display=True) for k in ORDER]
    if (
        not record["stop"]
        and record["checks"] == expected
        and record["sent"] == list(ORDER)
        and all(record.get("statuses", {}).get(a) in ACCEPTED for a in ORDER)
        and record.get("pending") == 0
        and [
            step["decision"]["effect"]
            for step in record.get("map", [])
            if step.get("decision", {}).get("effect")
        ]
        == list(ORDER)
        and sum(step.get("decision", {}).get("op") == "check" for step in record.get("map", []))
        == 3
        and not record["errors"]
        and not record["gaps"]
        and record["restoration"] == "RESTORED"
    ):
        return "PASS"
    return "INCONCLUSIVE"
