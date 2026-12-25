"""Structural hints and bounded choice windows for reviewed discovery maps."""

from typing import Any

from testos_contracts.ui_state import Surface

Row = dict[str, Any]
FORM = frozenset(
    (
        "radio",
        "date",
        "time",
        "length",
        "stepped",
        "pattern",
        "number",
        "range",
        "text",
        "search",
        "textarea",
        "email",
        "checkbox",
        "select",
        "multi",
    )
)
NAV = frozenset(
    (
        "tab",
        "scroll",
        "hover",
        "link",
        "fragment",
        "panel",
        "dialog_open",
        "pressed",
        "cycle",
        "nav_toggle",
        "icon_menu",
    )
)
GOALS = {
    "mixed": FORM | NAV,
    "forms": FORM,
    "navigation": NAV,
    "attachments": frozenset({"upload"}),
}


def describe(run: Row) -> list[Row]:
    """Hints only. Counts reflect observed controls, never coverage of an entire site."""
    pages = []
    for node in run["nodes"]:
        state = node["state"]
        surface = Surface.model_validate(state["surface"])
        inventory = state["inventory"]
        evidence = {
            k: inventory[k]
            for k in ("forms", "buttons", "canvases", "tables", "search", "menus", "dialogs")
            if k in inventory
        }
        if any(type(v) is not int or not 0 <= v < 2**31 for v in evidence.values()):
            raise ValueError("Invalid inventory")
        destinations = sorted(
            {e["to"] for e in run["edges"] if e["from"] == node["page"] and e["to"] >= 0}
        )
        roles = [
            name
            for key, name in (
                ("forms", "form"),
                ("tables", "table"),
                ("search", "search"),
                ("menus", "navigation"),
                ("canvases", "canvas"),
                ("dialogs", "dialog"),
            )
            if evidence.get(key)
        ]
        if destinations and "navigation" not in roles:
            roles.append("linked")
        groups: dict[int, Row] = {}
        for index, group, required in state.get("fields", []):
            if (
                type(group) is not int
                or not 0 <= group < 32
                or type(required) is not bool
                or type(index) is not int
                or not 0 <= index < surface.controls
            ):
                raise ValueError("Invalid field")
            bucket = groups.setdefault(group, dict(form=group, fields=[], required=[]))
            bucket["fields"].append(index)
            if required:
                bucket["required"].append(index)
        pages.append(
            dict(
                page=node["page"],
                hints=roles or ["unknown"],
                inventory=evidence,
                groups=list(groups.values()),
                destinations=destinations,
                controls=state["total"],
                visible=surface.visible,
                disabled=surface.disabled,
                state=surface.state,
                truncated=state.get("more_candidates", 0),
            )
        )
    return pages


def window(actions: list[Row], history: list[Row]) -> list[Row]:
    """Prefer unvisited pages, then untested control families and required inputs."""
    done = {x["id"] for x in history}
    pages = [x["page"] for x in history]
    kinds = [x["kind"] for x in history]
    remaining = [
        a
        for a in actions
        if a["id"] not in done
        and (pages.count(a["page"]) + 1) * (1 + len(a.get("chain", []))) <= 10
    ]
    ranked = sorted(
        remaining,
        key=lambda a: (
            pages.count(a["page"]),
            kinds.count(a["kind"]),
            not a["required"],
            a["ordinal"] if a["ordinal"] is not None else 500,
        ),
    )
    offered = ranked[:10]
    # Do not bury every observed issue behind the ten-card display limit.
    # Only swap in an already eligible candidate, keeping exploration order otherwise.
    if len(ranked) > 10 and not any(a.get("label_guard") for a in offered):
        flagged = next((a for a in ranked[10:] if a.get("label_guard")), None)
        if flagged:
            offered[-1] = flagged
    return offered


REASONS = {
    "disabled",
    "private",
    "hidden",
    "link_effect",
    "external",
    "query",
    "unknown_target",
    "form_action",
    "button_unreviewed",
    "no_option",
    "no_safe_check",
}


def gaps_for(run: Row, actions: list[Row], other: set[tuple[int, int]]) -> list[Row]:
    """Every in-scope ordinal appears once. Reasons do not authorize another interaction."""
    eligible = {(a["page"], a["ordinal"]): a for a in actions}
    gaps: list[Row] = []
    for node in run["nodes"]:
        state = node["state"]
        items = state["items"]
        hints = state.get("affordances")
        if (
            state["total"] != len(items)
            or len(items) > 500
            or (hints is not None and len(hints) != len(items))
        ):
            raise ValueError("Incomplete control inventory")
        counts: dict[str, list[int]] = {}
        for index, item in enumerate(items):
            if (node["page"], index) in eligible:
                continue
            hint = hints[index] if hints is not None else {}
            reason = hint.get("reason")
            if hint.get("kind") == "link" and item[2] < 0:
                reason = "outside_pages"
            elif hint.get("kind") or (node["page"], index) in other:
                reason = "separate_scope"
            elif reason not in REASONS:
                reason = "unclassified"
            counts.setdefault(reason, []).append(index)
        gaps.extend(dict(page=node["page"], reason=k, ordinals=v) for k, v in counts.items())
    return gaps


# Rechecking an archive never grants permission for additional work.
NEXT = {
    "outside_pages": "review_page_list",
    "query": "review_query_and_effects",
    "external": "keep_out_of_scope",
    "link_effect": "review_download_or_new_window",
    "form_action": "require_write_scope_and_oracle",
    "button_unreviewed": "define_expected_state_before_click",
    "hidden": "review_visible_parent_state",
    "disabled": "review_prerequisites",
    "private": "exclude_private_fields",
    "separate_scope": "preview_other_goal",
    "no_option": "provide_public_choices",
    "no_safe_check": "review_control_contract",
    "unknown_target": "review_destination",
    "unclassified": "refresh_discovery",
    "not_selected": "review_remaining_budget",
    "missing_evidence": "inspect_original_evidence",
}


_BARRIERS = {
    "hidden": {
        "closed_dialog",
        "closed_details",
        "parent_display_none",
        "display_none",
        "empty_box",
        "pointer_events_none",
        "transparent",
        "css_visibility",
        "ancestor_clip",
        "hidden_attribute",
        "parent_hidden",
        "aria_hidden",
    },
    "disabled": {"native_disabled", "inherited_disabled", "inert", "aria_disabled"},
    "button_unreviewed": {"unverified_target", "unknown_transition", "missing_expected_state"},
}


def control_context(hint: Row, size: int) -> Row:
    """Keep only bounded structural facts. A declaration never grants an action."""
    raw = hint.get("context")
    if hint.get("reason") not in ("disabled", "hidden") or raw is None:
        return {}
    if not isinstance(raw, dict) or type(raw.get("form_command")) is not bool:
        raise ValueError("Invalid control context")
    facts = dict(form_command=raw["form_command"])
    for key in ("group", "empty_lists"):
        if key in raw:
            if type(raw[key]) is not int or not 0 <= raw[key] <= size:
                raise ValueError("Invalid structural count")
            facts[key] = raw[key]
    controls = raw.get("controllers", [])
    if (
        not isinstance(controls, list)
        or len(controls) > 8
        or any(type(i) is not int or not 0 <= i < size for i in controls)
        or len(set(controls)) != len(controls)
    ):
        raise ValueError("Invalid controller references")
    if controls:
        facts["controllers"] = controls
    return facts


def declared_effects(run: Row) -> dict[tuple[int, int], dict[str, int]]:
    """Counts for controls already offered to the agent. Never send hidden targets."""
    effects: dict[tuple[int, int], dict[str, int]] = {}
    for node in run["nodes"]:
        hints = node["state"].get("affordances", [])
        for hint in hints:
            for i in control_context(hint, len(hints)).get("controllers", []):
                counts = effects.setdefault((node["page"], i), {})
                reason = hint["reason"]
                counts[reason] = counts.get(reason, 0) + 1
    return effects


def _review_gaps(run: Row, unresolved: list[Row], batches: list[tuple[Row, Row]]) -> list[Row]:
    """Attach observations to original controls only. A changed state never verifies a target."""
    inventory = {n["page"]: n["state"].get("affordances", []) for n in run["nodes"]}
    review: dict[tuple[int, int], Row] = {}
    for group in unresolved:
        reason = group["reason"]
        if reason not in _BARRIERS:
            continue
        for page, ordinal in group["controls"]:
            hints = inventory[page]
            hint = hints[ordinal] if ordinal < len(hints) else {}
            barrier = hint.get("barrier") if hint.get("reason") == reason else None
            review[page, ordinal] = dict(
                page=page,
                ordinal=ordinal,
                reason=reason,
                barrier=barrier if barrier in _BARRIERS[reason] else "unknown",
                observations=[],
            )
            context = control_context(hint, len(hints))
            if context and hint.get("reason") == reason:
                review[page, ordinal]["context"] = context
    for batch, (_, report) in enumerate(batches):
        if report.get("protocol") not in ("ui.paths/1", "ui.agent-session/1"):
            continue
        for field in ("observed_only", "dependencies"):
            for event in report.get(field, []):
                original = event["original"]
                if original is None or (event["page"], original) not in review:
                    continue
                review[event["page"], original]["observations"].append(
                    dict(
                        batch=batch,
                        path=event["path"],
                        depth=event["depth"],
                        trigger=event["trigger"],
                        **({"icon": event["icon"]} if "icon" in event else {}),
                        change=event["reason"],
                        excluded=event.get("excluded"),
                    )
                )
    for row in review.values():
        if "context" not in row:
            continue
        context = row["context"]
        observed = row["observations"]
        if context["form_command"] or any(e["excluded"] == "form_action" for e in observed):
            row["next_review"] = "require_write_scope_and_oracle"
        elif any(e["excluded"] for e in observed):
            row["next_review"] = "review_excluded_effect"
        elif observed:
            row["next_review"] = "preview_observed_path"
        elif context.get("controllers"):
            row["next_review"] = "review_declared_controller"
        elif "group" in context:
            row["next_review"] = "review_blocking_container"
        else:
            row["next_review"] = NEXT[row["reason"]]
    return [review[key] for key in sorted(review)]


def coverage(run: Row, batches: list[tuple[Row, Row]], *, review_gaps: bool = False) -> Row:
    """Union by page and control within one discovery. Retain failed attempts."""
    sizes = {node["page"]: node["state"]["total"] for node in run["nodes"]}
    universe = {(page, i) for page, n in sizes.items() for i in range(n)}
    reasons: dict[tuple[int, int], str] = {}
    attempted: set[tuple[int, int]] = set()
    failed: set[tuple[int, int]] = set()
    verified: dict[tuple[int, int], str] = {}
    available: dict[tuple[int, int], str] = {}
    for draft, report in batches:
        actions = {a["id"]: a for a in draft["actions"]}
        for a in actions.values():
            if a["ordinal"] is None and (a.get("chain") or a["kind"] == "icon_menu"):
                continue
            key = (a["page"], a["ordinal"])
            if key not in universe or available.setdefault(key, a["kind"]) != a["kind"]:
                raise ValueError("Control scope changed")
        for group in draft["excluded"]:
            for idx in group["ordinals"]:
                key = (group["page"], idx)
                if key not in universe or group["reason"] not in NEXT:
                    raise ValueError("Invalid exclusion")
                reasons[key] = group["reason"]
        for item in report["history"]:
            action = actions[item["id"]]
            if action["ordinal"] is None and (action.get("chain") or action["kind"] == "icon_menu"):
                continue
            key = (action["page"], action["ordinal"])
            if action.get("chain") and len(item["trail"]) != 1 + len(action["chain"]):
                continue
            attempted.add(key)
            if item["result"] == "FAIL":
                failed.add(key)
            if item["result"] in ("PASS", "FAIL") and item["operated"]:
                verified[key] = action["kind"]
    counts: dict[str, int] = {}
    for kind in verified.values():
        counts[kind] = counts.get(kind, 0) + 1
    todo: dict[str, list[list[int]]] = {}
    for key in sorted(universe - verified.keys()):
        reason = (
            "missing_evidence"
            if key in attempted
            else "not_selected"
            if key in available
            else reasons.get(key, "unclassified")
        )
        todo.setdefault(reason, []).append(list(key))
    unresolved = [
        dict(reason=r, next=NEXT[r], count=len(indices), controls=indices)
        for r, indices in sorted(todo.items())
    ]
    result: Row = dict(
        discovered=len(universe),
        verified=len(verified),
        unverified=len(universe) - len(verified),
        failed=len(failed),
        by_kind=counts,
        pages=[
            dict(page=p, discovered=n, verified=sum(page == p for page, _ in verified))
            for p, n in sizes.items()
        ],
        unresolved=unresolved,
    )
    if review_gaps:
        result["gap_review"] = _review_gaps(run, unresolved, batches)
    return result


def path_summary(draft: Row, history: list[Row], discovered: int) -> Row:
    """Keep dynamic targets out of the initial inventory and report actual edges separately."""
    actions = {a["id"]: a for a in draft["actions"]}
    verified = set()
    dynamic = 0
    supplemental = 0
    edges = []
    observed_only = []
    for item in history:
        a = actions[item["id"]]
        trail = item["trail"]
        reached = len(trail) == 1 + len(a["chain"]) and trail[-1].get("executed") is True
        if reached and item["result"] in ("PASS", "FAIL"):
            if a["kind"] == "icon_menu":
                supplemental += int(item["result"] == "PASS" and item["recovered"] is True)
            elif a["ordinal"] is None:
                dynamic += 1
            else:
                verified.add((a["page"], a["ordinal"]))
        if item["result"] == "PASS":
            for i, frame in enumerate(trail):
                for blocked in frame.get("held", []):
                    icon = frame.get("kind") == "icon_menu"
                    if icon and blocked["original"] not in a["hidden_links"]:
                        raise ValueError("Menu observation outside the original group")
                    observed_only.append(
                        dict(
                            page=a["page"],
                            path=item["id"],
                            trigger=None if icon else frame["ordinal"],
                            **({"icon": frame["ordinal"]} if icon else {}),
                            depth=i + 1,
                            **blocked,
                        )
                    )
                for e in frame["available"]:
                    edges.append(
                        dict(
                            page=a["page"],
                            path=item["id"],
                            depth=i + 1,
                            trigger=frame["ordinal"],
                            source_state=frame["before"],
                            target_state=frame["active"],
                            target=e["target"]["ordinal"],
                            original=e["original"],
                            kind=e["target"]["kind"],
                            reason=e["reason"],
                            replayed=i < len(a["chain"]) and e == a["chain"][i],
                        )
                    )
    return dict(
        verified=len(verified),
        unverified=discovered - len(verified),
        dynamic_verified=dynamic,
        **(
            {"supplemental_verified": supplemental}
            if any(a["kind"] == "icon_menu" for a in actions.values())
            else {}
        ),
        dependencies=edges,
        observed_only=observed_only,
    )


def view_changes(previous: Row, current: Row) -> Row:
    """Report differences in availability only. No union of checks across devices."""
    if any(previous.get(k) != current.get(k) for k in ("engine_version", "os")):
        raise ValueError("Different runtime")
    before = {node["page"]: node["state"] for node in previous["nodes"]}
    after = {node["page"]: node["state"] for node in current["nodes"]}
    if not before or before.keys() != after.keys():
        raise ValueError("Incomplete page sets")
    changes = []
    unpaired = []
    for page, left in before.items():
        right = after[page]
        if left["surface"]["structure"] != right["surface"]["structure"]:
            unpaired.append(page)
            continue
        if (
            any(
                state["total"] != len(state["affordances"]) or state["total"] != len(state["items"])
                for state in (left, right)
            )
            or left["total"] != right["total"]
        ):
            raise ValueError("Missing visibility observations")
        for idx, (a, b) in enumerate(zip(left["affordances"], right["affordances"], strict=True)):
            old, new = a.get("reason"), b.get("reason")
            if (
                (old == "hidden") == (new == "hidden")
                or old in ("private", "disabled")
                or new in ("private", "disabled")
            ):
                continue
            changes.append(
                dict(
                    page=page,
                    ordinal=idx,
                    tag=right["items"][idx][0],
                    change="exposed" if old == "hidden" else "hidden",
                )
            )
    return dict(
        source=previous["viewport"],
        target=current["viewport"],
        changes=changes,
        unpaired_pages=sorted(unpaired),
        status="OBSERVATION",
    )
