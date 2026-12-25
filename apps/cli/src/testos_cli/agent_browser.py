"""Bounded public page discovery and replayable UI proposals from verified evidence."""

from __future__ import annotations

from typing import Any

from testos_gui.tour import Tour

from . import connection, ui_map, ui_tour
from .local_retest import read
from .project_scan import fingerprint
from .ui_report import validate_replay

Row = dict[str, Any]


def propose_browser(link: connection.Connection, objective: str) -> tuple[Row, Row]:
    result: Row = dict(
        objective=objective,
        status="NEEDS_INPUT",
        execution="NOT_RUN",
        release="UNDECIDED",
        missing=[],
        next_step="Ask the operator to open TestOS-Review.",
    )
    path = link.root / "target.json"
    if not path.exists():
        result.update(
            missing=["loopback_origin"],
            next_step="Ask the operator to bind the public loopback origin in setup.",
        )
        return result, {}
    target = read(path)
    if target["connection"] != link.pin:
        raise ValueError("Wrong origin")
    if objective == "discover":
        tour = Tour(origin=target["origin"], pages=["/"], discover=True, pixels=True, max_pages=8)
    else:
        active = link.active()
        if (
            not active
            or active.result()["state"] != "COMPLETED"
            or active.ticket.get("methods") != ["ui"]
        ):
            result.update(missing=["completed_ui_discovery"], next_step="Propose discover first.")
            return result, {}
        source = read(active.folder / "receipt.json")["sources"]["ui"]
        folder = active.folder / source["id"]
        previous = Tour.model_validate(read(folder / "plan.json"))
        if (
            previous.origin != target["origin"]
            or not previous.discover
            or previous.toggles
            or previous.session
        ):
            raise ValueError("Use a completed discovery from this connection")
        data = validate_replay(folder, source["sha"], ui_tour.signature(previous, False))
        if (
            data["gaps"]
            or data["sample"]
            or any(n["navigation"] != "loaded" for n in data["runs"][0]["nodes"])
        ):
            result.update(missing=["complete_discovery"], next_step="Inspect discovery gaps first.")
            return result, {}
        mode = "pages" if objective == "expand" else "checks"
        try:
            tour, details = ui_map.propose(previous, data, mode)
        except ValueError:
            result.update(
                missing=["no_eligible_" + mode],
                next_step="No eligible observed change. Review the discovery.",
            )
            return result, {}
        if objective == "interact":
            tour = Tour.model_validate(
                dict(tour.model_dump(), toggles=tour.model_dump()["toggles"][:10], discover=False)
            )
        result.update(
            source=source["sha"],
            omitted=details["omitted_by_budget"] + max(0, details["checks"] - 10),
        )
    draft = dict(format="agent-plan/2", ui=tour.model_dump(mode="json"))
    result.update(
        status="DRAFT",
        pages=len(tour.pages),
        checks=len(tour.toggles),
        plan=fingerprint(draft),
        review=[
            "loopback_chromium_screenshots",
            "reversible_controls_only" if tour.toggles else "no_form_submissions",
        ],
    )
    return result, draft
