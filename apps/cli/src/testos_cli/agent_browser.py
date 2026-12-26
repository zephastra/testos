"""Bounded public page discovery and replayable UI proposals from verified evidence."""

from __future__ import annotations

from typing import Any

from testos_gui.tour import Tour

from . import connection, ui_map, ui_tour
from .local_retest import read
from .project_scan import fingerprint
from .ui_report import validate_replay

Row = dict[str, Any]


def propose_browser(
    link: connection.Connection,
    objective: str,
    operations: list[int] | None = None,
    asset: str | None = None,
) -> tuple[Row, Row]:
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
        # Use only indexes scoped to this verified observation. Never accept a new path or selector.
        catalog: list[Row]
        if objective == "interact":
            catalog = [
                dict(
                    index=i, page=tour.pages.index(op.path) + 1, kind=getattr(op, "kind", "toggle")
                )
                for i, op in enumerate(tour.toggles[:32], 1)
            ]
        else:
            catalog = [
                dict(
                    index=i,
                    kind="observed_link",
                    parents=[
                        node["page"] + 1
                        for node in data["runs"][0]["nodes"]
                        if p in node["state"].get("suggested_pages", [])
                    ],
                )
                for i, p in enumerate(tour.pages[len(previous.pages) :], 1)
            ]
        if operations is not None:
            if (
                asset != source["sha"]
                or not 1 <= len(operations) <= min(len(catalog), 8)
                or any(type(i) is not int or not 1 <= i <= len(catalog) for i in operations)
                or len(set(operations)) != len(operations)
            ):
                raise ValueError("Select distinct candidates from this discovery")
            chosen = operations
        else:
            if asset is not None:
                raise ValueError("Select candidates with the discovery ID")
            chosen = list(range(1, min(len(catalog), 10) + 1))
        if objective == "interact":
            toggles = tour.model_dump()["toggles"]
            tour = Tour.model_validate(
                dict(tour.model_dump(), toggles=[toggles[i - 1] for i in chosen], discover=False)
            )
            total = details["checks"]
        else:
            additions = tour.pages[len(previous.pages) :]
            tour = Tour.model_validate(
                dict(
                    tour.model_dump(), pages=[*previous.pages, *(additions[i - 1] for i in chosen)]
                )
            )
            total = len(additions)
        result.update(
            source=source["sha"],
            catalog=catalog,
            selected=chosen,
            omitted=details["omitted_by_budget"] + total - len(chosen),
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
