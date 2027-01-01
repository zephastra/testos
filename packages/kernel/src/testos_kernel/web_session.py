"""Judge only a reviewed display comparison, never a model opinion or page load."""

from typing import Any

from testos_contracts.web_session import Comparison, DisplayGoal, SessionPlan, Step

Row = dict[str, Any]


def evaluate(plan: SessionPlan, obs: Row) -> Row:
    states = obs["states"]
    trace = obs["actions"]
    seen: set[int] = set()
    loaded = set()
    last = None
    complete = (
        not (obs["stop"] or obs["gaps"] or obs["incidents"])
        and obs["login"] == ("CONFIRMED" if plan.site.login else "NONE")
        and bool(states)
        and bool(trace)
        and len(trace) <= plan.turns
        and obs["recovery"] in ("NOT_REQUIRED", "RESTORED")
        and not (set(obs["posts"]) - {"login"})
    )
    if plan.site.login and not 200 <= obs["posts"].get("login", 0) < 400:
        complete = False
    for state in states:
        loaded.add(state["page"])
        if not 1 <= state["page"] <= len(plan.site.views) or state["truncated"]:
            complete = False
    for i, item in enumerate(trace):
        ident = item["id"]
        rule: Step | Comparison | DisplayGoal | None = None
        if type(ident) is int and 1 <= ident <= len(plan.steps):
            rule = plan.steps[ident - 1]
        elif type(ident) is int and ident == 0 and i == len(trace) - 1:
            rule = plan.compare
        if (
            not rule
            or ident in seen
            or not set(rule.after) <= seen
            or rule.page != item["page"]
            or (rule.destination or rule.page) != item.get("to")
            or item.get("completed") is not True
            or (last is not None and last != rule.page)
            or rule.page not in loaded
            or item.get("to") not in loaded
        ):
            complete = False
            break
        if ident and plan.steps[ident - 1].kind in ("fill", "select", "check"):
            if item.get("restored") is not True or obs["recovery"] != "RESTORED":
                complete = False
        seen.add(ident)
        last = item["to"]
    result = obs["comparison"]
    if isinstance(plan.compare, DisplayGoal):
        complete = complete and (
            result.get("list_source") in ("column", "definition")
            and result.get("detail_source") == "label_pairs"
            and result.get("unique_entry") is True
            and type(result.get("dialog_count")) is int
            and result["dialog_count"] == 1
        )
    verified = (
        complete
        and plan.compare is not None
        and 0 in seen
        and result.get("unique") is True
        and result.get("opened") is True
        and result.get("same_record") is True
        and type(result.get("matched")) is bool
    )
    gate = "INCONCLUSIVE"
    if verified:
        gate = "PASS" if result["matched"] else "BLOCK"
    return dict(
        rules="web-session-review/1",
        scope="one_visible_record_display_only",
        gate=gate,
        release="UNDECIDED",
        registered_pages=len(plan.site.views),
        observed_pages=len(loaded),
        unvisited_pages=sorted(set(range(1, len(plan.site.views) + 1)) - loaded),
        observed_states=len(states),
        approved_steps=len(plan.steps),
        completed_steps=len(seen - {0}),
        untested_steps=sorted(set(range(1, len(plan.steps) + 1)) - seen),
        detail_opened=result.get("opened") is True,
        planned=int(bool(plan.compare)),
        verified=int(verified),
        failed=["display_mismatch"] if gate == "BLOCK" else [],
        evidence_complete=verified,
    )
