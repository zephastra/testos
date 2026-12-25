"""Pure, privacy-minimized projection over UI evidence. No authorization or release verdict."""

from typing import Any

from testos_contracts.ui_state import ACTIONS, Surface, Transition, command_matches

Record = dict[str, Any]


def state_map(runs: list[Record]) -> Record:
    profiles: list[Record] = []
    counts: dict[str, int] = dict(states=0, transitions=0, unverified=0, outside=0)
    for run in runs:
        pages: list[Record] = []
        for node in run["nodes"]:
            info = node["state"]
            raw = info.get("surface")
            if not raw:
                continue
            surface = Surface.model_validate(raw)
            states = {surface.state}
            transitions = []
            for step in info.get("checks", []):
                if not step.get("executed") or not step.get("before"):
                    continue
                transition = Transition(
                    action=ACTIONS[step["kind"]],
                    before=step["before"],
                    observed=step.get("observed"),
                    after=step.get("after"),
                    result=step["result"],
                )
                states.update(
                    v for v in (transition.before, transition.observed, transition.after) if v
                )
                transitions.append({"id": step["id"], **transition.model_dump()})
            extras = sum(
                step["kind"] == "icon_menu" and step["result"] in ("PASS", "FAIL")
                for step in info.get("checks", [])
            )
            verified = node["assertions_verified"] - extras
            unverified = max(0, info["total"] - verified)
            counts["states"] += len(states)
            counts["transitions"] += len(transitions)
            counts["unverified"] += unverified
            pages.append(
                dict(
                    page=node["page"],
                    initial=surface.model_dump(),
                    states=len(states),
                    transitions=transitions,
                    unverified=unverified,
                    verified=verified,
                    **({"supplemental_verified": extras} if extras else {}),
                    failed=sum(c["result"] == "FAIL" for c in info.get("checks", [])),
                    gaps=len(node["gaps"]),
                    suggestions=len(info.get("suggested_pages", [])),
                )
            )
        outside = sum(e["reason"] == "outside_plan" for e in run["edges"])
        counts["outside"] += outside
        profiles.append(dict(profile=run["profile"], pages=pages, outside=outside))
    return dict(protocol="ui.map/1", counts=counts, profiles=profiles)


def check_observations(data: Record) -> None:
    """Verify the map against page-level observations before exposing it as evidence."""
    runs = data["runs"]
    if not runs or data["state_map"] != state_map(runs):
        raise ValueError("Map does not match the original observations")
    for run in runs:
        if run.get("explore") != "state-v1":
            raise ValueError("Missing state map profile")
        for node in run["nodes"]:
            info = node["state"]
            checks = info.get("checks", [])
            if "surface" not in info and not node["gaps"]:
                raise ValueError("Missing initial observation")
            if (
                node["actions_executed"] != sum(c["executed"] is True for c in checks)
                or node["assertions_verified"]
                != sum(c["result"] in ("PASS", "FAIL") for c in checks)
                or any(
                    c["result"] in ("PASS", "FAIL") and c.get("executed") is not True
                    for c in checks
                )
            ):
                raise ValueError("Invalid interaction counts")
            for c in checks:
                if c["result"] == "PASS" and (
                    (
                        c.get("expected", {}).get("state") == "command"
                        and (
                            not command_matches(c.get("actual", {}))
                            or c["before"] == c.get("observed")
                            or c.get("settled") != c.get("observed")
                            or c["before"] != info["surface"]["state"]
                        )
                    )
                    or node["navigation"] != "loaded"
                    or info.get("fresh_state") is not True
                    or not all(c.get(k) for k in ("before", "observed", "after"))
                    or (c["kind"] != "button" and c["before"] != c["after"])
                ):
                    raise ValueError("Incomplete state evidence")


def compare_maps(previous: Record, current: Record) -> Record:
    """Differences are review priorities only. No new pass is inferred from old results."""

    def index(data: Record) -> dict[tuple[str, int], Record]:
        return {
            (g["profile"], p["page"]): p
            for g in data["state_map"]["profiles"]
            for p in g["pages"]
            if not p["gaps"]
        }

    old, new = index(previous), index(current)
    result: Record = {
        "changed": [],
        "missing": [],
        "new": [],
        "unchanged": [],
        "prior_failures": [],
    }
    for key in sorted(old.keys() | new.keys()):
        label = f"{key[0]}-p{key[1]}"
        if key in old and old[key]["failed"]:
            result["prior_failures"].append(label)
        if key not in new:
            result["missing"].append(label)
        elif key not in old:
            result["new"].append(label)
        elif old[key]["initial"] != new[key]["initial"]:
            result["changed"].append(label)
        else:
            result["unchanged"].append(label)
    return result
