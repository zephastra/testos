"""Offline review of previously verified, single-step prerequisites. Never grants a replay."""

from collections import defaultdict
from typing import Any

Row = dict[str, Any]
Batch = tuple[Row, Row]
Trigger = tuple[int, str, int, str]
Effect = tuple[int, str, str]


def _observations(batches: list[Batch]) -> dict[Trigger, list[tuple[Effect, ...] | None]]:
    observations: dict[Trigger, list[tuple[Effect, ...] | None]] = defaultdict(list)
    for draft, report in batches:
        if draft["goal"] != "paths" or draft.get("follow"):
            continue
        actions = {a["id"]: a for a in draft["actions"]}
        for item in report["history"]:
            action = actions[item["id"]]
            if action.get("chain") != []:
                continue
            op = action["op"]
            key = (action["page"], op["kind"], op["ordinal"], op["digest"])
            if item["result"] != "PASS" or not item["operated"] or not item["recovered"]:
                observations[key].append(None)
                continue
            # Only edges with an original target belong to the discovery inventory.
            effects: set[Effect] = set()
            for group in ("observed_only", "dependencies"):
                for edge in report[group]:
                    if (
                        edge["path"] == item["id"]
                        and edge["page"] == action["page"]
                        and edge["depth"] == 1
                        and edge["original"] is not None
                    ):
                        effects.add((edge["original"], edge["reason"], edge.get("excluded", "")))
            observations[key].append(tuple(sorted(effects)))
    return observations


def review_commands(gaps: list[Row]) -> list[Row]:
    """List disabled form commands without inferring permissions or missing business data."""
    return [
        dict(
            page=g["page"],
            ordinal=g["ordinal"],
            enabling_observed=any(e["change"] == "enabled" for e in g["observations"]),
            enabling_paths=[
                dict(batch=e["batch"], path=e["path"], depth=e["depth"])
                for e in g["observations"]
                if e["change"] == "enabled"
            ],
            empty_lists=g["context"].get("empty_lists"),
            next_review=g["next_review"],
        )
        for g in gaps
        if g["reason"] == "disabled" and g.get("context", {}).get("form_command")
    ]


def compare_prerequisites(
    previous: Row, prior: list[Batch], current: Row, batches: list[Batch]
) -> Row:
    """Compare observed effects only within matching scopes and unchanged page inventories."""
    old, new = _observations(prior), _observations(batches)
    if not old and not new:
        raise ValueError("Include first-level path histories")

    def inventory(run: Row) -> dict[int, Row]:
        return {
            node["page"]: {
                k: node["state"].get(k)
                for k in (
                    "surface",
                    "items",
                    "affordances",
                    "menu_icons",
                    "candidates",
                    "view_context",
                )
            }
            for node in run["nodes"]
        }

    def visible(attempts: list[tuple[Effect, ...] | None]) -> list[Row]:
        return [
            dict(ordinal=i, change=reason, excluded=excluded or None)
            for i, reason, excluded in sorted({e for a in attempts if a for e in a})
        ]

    before, after = inventory(previous), inventory(current)
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    rows = []
    for key in sorted(old.keys() | new.keys()):
        page, kind, index, _ = key
        left, right = old.get(key, []), new.get(key, [])
        if page in changed:
            status = "inventory_changed"
        elif None in left or None in right:
            status = "incomplete"
        elif len(set(left)) > 1 or len(set(right)) > 1:
            status = "inconsistent"
        elif not right:
            status = "not_replayed"
        elif not left:
            status = "new_observation"
        elif left[0] != right[0]:
            status = "effects_changed"
        else:
            status = "repeated"
        rows.append(
            dict(
                page=page,
                kind=kind,
                index=index,
                source="icon" if kind == "icon_menu" else "control",
                status=status,
                prior=visible(left),
                current=visible(right),
                prior_attempts=len(left),
                current_attempts=len(right),
            )
        )
    return dict(
        scope="first_level_observed_effects",
        execution="NOT_RUN",
        changed_inventories=changed,
        triggers=rows,
        review_required=sum(r["status"] != "repeated" for r in rows),
    )
