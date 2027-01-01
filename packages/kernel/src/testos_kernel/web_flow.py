"""Fresh-page checks are evidence about the UI only, never about storage."""

from collections import Counter
from dataclasses import dataclass
from typing import Any

from .web_exercise import ACCEPTED, ORDER, Stop

Row = dict[str, Any]


@dataclass(frozen=True)
class Item:
    key: str
    text: str
    exact: bool


def baseline(items: list[Item]) -> dict[str, str]:
    result = {i.key: i.text for i in items}
    if len(items) != len(result) or "" in result:
        raise Stop("ambiguous_rows")
    return result


class MarkedCollection:
    """Full, in-memory before/after check for a client-assigned, immutable record key.

    Existing display keys need not be unique. Preserve every occurrence and all row
    content. Only a new, unique exact key can ever be selected by this check.
    """

    def __init__(self, before: list[Item], marker: str):
        if not marker or any(marker in i.text or marker == i.key for i in before):
            raise Stop("marker_already_present")
        self.marker = marker
        self.original = Counter((i.key, i.text) for i in before)

    def verify(self, rows: list[Item], *, present: bool) -> None:
        hits = [i for i in rows if self.marker in i.text or i.key == self.marker]
        if len(hits) != int(present) or any(
            i.key != self.marker or not i.exact or self.marker not in i.text for i in hits
        ):
            raise Stop("record_not_unique" if present else "absence_unconfirmed")
        observed = Counter((i.key, i.text) for i in rows if i.key != self.marker)
        if observed != self.original:
            raise Stop("other_rows_changed")


def identify(before: dict[str, str], items: list[Item], marker: str, expected: str | None) -> str:
    snapshot = baseline(items)
    hits = [item for item in items if item.exact and marker in item.text]
    if len(hits) != 1 or sum(marker in i.text for i in items) != 1:
        raise Stop("record_not_unique")
    key = hits[0].key
    if key in before or (expected is not None and expected != key):
        raise Stop("identity_mismatch")
    del snapshot[key]
    if snapshot != before:
        raise Stop("other_rows_changed")
    return key


def confirmed_failure(record: Row) -> str:
    """A later shutdown error cannot undo a completed negative observation."""
    for check in record["checks"]:
        action = check.get("action")
        if (
            action not in record["sent"]
            or record["statuses"].get(action) not in ACCEPTED
            or check.get("fresh_list") is not True
            or check.get("identity") is not True
        ):
            continue
        if action == "delete" and check.get("still_present") is True:
            return "delete_not_reflected"
        if (
            action in ("create", "update")
            and check.get("reopened") is True
            and check.get("matched") is False
            and check.get("fields")
            and (not record["search"] or check.get("search") is True)
        ):
            return "field_mismatch"
    return ""


def verdict(record: Row) -> str:
    if confirmed_failure(record):
        return "BLOCK"
    if record["stop"] in ("field_mismatch", "delete_not_reflected"):
        return "BLOCK"
    actions = [r.get("decision", {}) for r in record["map"]]
    if (
        record["stop"]
        or (
            record.get("auth_plan")
            and (record.get("login") != "CONFIRMED" or not record.get("login_requests"))
        )
        or record.get("scope") != "UI_ONLY"
        or record.get("cleanup_attempted") is not False
        or record.get("observer_errors") != 0
        or record["gaps"]
        or record["errors"]
        or record.get("pending") != 0
        or record["cleanup"] != "ABSENCE_VERIFIED"
        or record["sent"] != list(ORDER)
        or [a["effect"] for a in actions if a.get("effect")] != list(ORDER)
        or sum(a.get("op") == "check" for a in actions) != len(ORDER)
        or record["baseline"] is not True
        or len(record["checks"]) != len(ORDER)
    ):
        return "INCONCLUSIVE"
    for action, check in zip(ORDER, record["checks"], strict=True):
        if record.get("list_fields"):
            if (
                check.get("response_unchanged_neighbors") is not True
                or check.get("list_verified") is not True
                or (record["search"] and check.get("query_verified") is not True)
                or check.get("rows") != record["baseline_rows"] + int(action != "delete")
                or check.get("cells") != (0 if action == "delete" else record["list_fields"])
            ):
                return "INCONCLUSIVE"
        if (
            record["statuses"].get(action) not in ACCEPTED
            or check.get("action") != action
            or check.get("fresh_list") is not True
            or check.get("identity") is not True
            or check.get("unchanged_neighbors") is not True
            or (record["search"] and check.get("search") is not True)
            or (record.get("search_read") and check.get("search_read") is not True)
            or (
                record.get("detail_read")
                and action != "delete"
                and check.get("detail_matched") is not True
            )
            or (
                action != "delete"
                and (
                    check.get("reopened") is not True
                    or not check.get("fields")
                    or check.get("matched") is not True
                )
            )
        ):
            return "INCONCLUSIVE"
    return "PASS"
