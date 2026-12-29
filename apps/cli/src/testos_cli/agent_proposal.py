"""Read-only suggestions for a coding assistant and a matching local draft writer."""

import csv
import json
import os
from pathlib import Path
from typing import Any

import typer
from testos_gui.tour import Tour

from . import agent_kit, connection, local_plan, professional
from .capability_catalog import registry
from .local_retest import read, write
from .project_scan import fingerprint

Row = dict[str, Any]
CHOICES = (
    "auto",
    "project",
    "api",
    "ui",
    "web",
    "load",
    "soak",
    "form",
    "verification",
    "data",
    "state",
)
PROPOSAL = dict(
    type="object",
    additionalProperties=False,
    properties=dict(
        pick=dict(type="string", pattern="^[0-9a-f]{64}$", minLength=64, maxLength=64),
        objective=dict(
            type="string",
            enum=[
                *CHOICES,
                *sorted(
                    {
                        entry.objective
                        for entry in registry().entries()
                        if entry.factory and entry.objective
                    }
                ),
                "pack",
                "delivery_sources",
                "flow",
                "journey",
                "regression",
                "contract",
                "examples",
                "reuse",
                "requirement",
                "changes",
                "discover",
                "expand",
                "interact",
            ],
        ),
        target=dict(type="integer", minimum=1, maximum=32),
        rule=dict(type="integer", minimum=1, maximum=100),
        parallel_step=dict(type="integer", minimum=1, maximum=8),
        get_step=dict(type="integer", minimum=1, maximum=8),
        operations=dict(
            type="array", minItems=1, maxItems=8, items=dict(type="integer", minimum=1, maximum=32)
        ),
        recipe=dict(type="string", minLength=2, maxLength=8192),
        asset=dict(type="string", minLength=64, maxLength=64, pattern="^[0-9a-f]{64}$"),
    ),
)


def propose(
    root: Path,
    objective: str = "auto",
    get_step: int | None = None,
    *,
    origin: str = "",
    page: str = "/",
    marker: str = "",
    users: int | None = None,
    seconds: int | None = None,
    p95_ms: int | None = None,
    ref: str = "",
    spec: Path | None = None,
    reference: str = "",
    candidate: str = "",
    key: str = "",
    repeated: str = "",
    database: str = "",
    table_key: list[str] | None = None,
    workers: int | None = None,
    save: bool = False,
    preview: Row | None = None,
) -> Row:
    from .agent_plan import Plan

    if objective not in CHOICES or (
        get_step is not None
        and (type(get_step) is not int or not 1 <= get_step <= 8 or objective not in ("web", "api"))
    ):
        raise ValueError("Select an observed GET in an API plan")
    scan = local_plan.prepare(root, origin, page, spec=spec)
    inventory = scan["inventory"]
    contracts = scan["contracts"]
    single = len(contracts) == 1 and "select_one_spec" not in scan["gaps"]
    steps = contracts[0]["steps"] if single else []
    choices = []
    if inventory["tests"]:
        choices.append("project")
    if steps:
        choices.append("api")
    if objective == "auto":
        if len(choices) == 1:
            objective = choices[0]
    if (
        (
            objective not in ("load", "soak")
            and (marker or users is not None or seconds is not None or p95_ms is not None)
        )
        or (objective not in ("form", "verification") and ref)
        or (objective not in ("data", "state") and (reference or candidate))
        or (objective != "data" and key)
        or (objective != "state" and (repeated or database or table_key or workers is not None))
        or (objective not in ("ui", "api", "web", "load", "soak") and origin)
        or (objective not in ("api", "web") and spec)
        or (objective == "api" and page != "/")
    ):
        raise ValueError("Options do not match the selected objective")
    missing: list[str] = []
    review: list[str] = []
    recipe: Row = dict(format="agent-plan/1")
    if "partial_inventory" in scan["gaps"]:
        review.append("partial_inventory")
    if objective == "auto":
        missing.append("select_objective")
    if objective == "project":
        if not inventory["tests"]:
            missing.append("recognized_project_tests")
        recipe["project"] = True
        review.append("trusted_code_and_selected_project_tests")
    if objective in ("ui", "web", "api", "load", "soak") and not origin:
        missing.append("loopback_origin")
    if objective in ("web", "api"):
        if not steps:
            missing.append(
                "select_one_spec" if "select_one_spec" in scan["gaps"] else "inline_openapi_get"
            )
        if get_step is not None and get_step > len(steps):
            raise ValueError("No such GET")
        if steps:
            recipe["api"] = dict(
                origin=origin, steps=steps if get_step is None else [steps[get_step - 1]]
            )
        review.append(
            "get_routes_required_types_and_bounds"
            if any(s.get("bounds") for s in recipe.get("api", {}).get("steps", []))
            else "get_routes_and_required_types_only"
        )
        if "partial_api_scope" in scan["gaps"]:
            review.append("omitted_operations")
    if objective in ("web", "ui"):
        if origin:
            recipe["ui"] = Tour(origin=origin, pages=[page], pixels=True).model_dump(mode="json")
        review.append("fixed_page_and_local_screenshots_only")
    if objective in ("load", "soak"):
        if not marker:
            missing.append("public_response_marker")
        if users is None:
            missing.append("users")
        if seconds is None:
            missing.append("seconds")
        if p95_ms is None:
            review.append("no_latency_acceptance")
        review.append("explicit_get_load_budget")
        recipe["load"] = dict(
            url=origin + page,
            marker=marker,
            users=users,
            seconds=seconds,
            profile="steady" if objective == "load" else "soak",
            p95_ms=p95_ms,
        )
    if objective in ("form", "verification"):
        if not ref:
            missing.append("registered_" + objective + "_reference")
        elif objective == "form":
            from .form_workflow import opened

            opened(root, ref)
            recipe["form"] = ref
        else:
            plan, fixture = professional.pinned(root, ref)
            recipe.update(verification=plan.model_dump(mode="json"), fixture=fixture)
        review.append("effects_independent_expectations_and_recovery")
    if objective in ("data", "state"):
        if not reference:
            missing.append("reference")
        if not candidate:
            missing.append("candidate")
    if objective == "data":
        if not key:
            missing.append("key")
        if not missing:
            recipe, _, _ = connection.csv_recipe(root, reference, candidate, key)
        review.append("exact_csv_text_by_key")
    if objective == "state":
        from .state_check import Plan as StatePlan

        if database and not table_key:
            missing.append("table_key")
        if table_key and not database:
            missing.append("database")
        keys: dict[str, list[str]] = {}
        for pair in table_key or []:
            table, _, column = pair.partition(".")
            if not table or not column:
                raise ValueError("Use table.column for each key")
            keys.setdefault(table, []).append(column)
        if not missing:
            recipe = StatePlan.model_validate(
                dict(
                    format="state-check/3"
                    if database.endswith(".testos-db.json")
                    else "state-check/2"
                    if repeated
                    else "state-check/1",
                    reference=reference,
                    candidate=candidate,
                    repeated=repeated or None,
                    database=database or None,
                    keys=keys,
                    workers=workers,
                )
            ).model_dump(exclude_none=True)
        review.append("independent_reference_and_final_snapshots")
    path = root / "testos.json"
    exists = os.path.lexists(path)
    if not missing and objective not in ("state", "data"):
        parsed = Plan.model_validate(recipe)
        parsed.order()
        if parsed.load:
            from .local_load import build

            load = parsed.load
            build(load.url, load.marker, load.profile, load.users, load.seconds, load.p95_ms)
    if not missing and preview is not None:
        preview.update(recipe)
    if not missing and save:
        write(path, recipe)
    response: Row = dict(
        status="NEEDS_INPUT" if missing else "DRAFT",
        objective=objective,
        candidates=choices,
        missing=missing,
        review=review,
        existing_plan=exists,
        execution="NOT_RUN",
        release="UNDECIDED",
        saved=save and not missing,
        gets=[
            dict(step=i, required_types=sorted(s["fields"].values()))
            for i, s in enumerate(steps, 1)
        ],
        selected_get=get_step,
        tests=inventory["tests"],
        next_step="Review the existing local plan."
        if exists
        else "Ask the operator for missing inputs."
        if missing
        else "Review the local draft before approval.",
    )
    if save and not missing:
        response.update(
            plan=fingerprint(recipe), next_step="Review testos approve before authorizing once."
        )
    return response


def draft_plan(
    objective: str = typer.Argument("auto"),
    connection_path: Path | None = typer.Option(None, "--connection"),
    origin: str = "",
    page: str = "/",
    get_step: int | None = None,
    spec: Path | None = None,
    marker: str = "",
    users: int | None = None,
    seconds: int | None = None,
    p95_ms: int | None = None,
    ref: str = "",
    reference: str = "",
    candidate: str = "",
    key: str = "",
    repeated: str = "",
    database: str = "",
    table_key: list[str] | None = None,
    workers: int | None = None,
) -> None:
    """Create testos.json from an objective and observed options. No execution or overwrite."""
    try:
        root = connection.operator(connection_path).bound_project()
        result = propose(
            root,
            objective,
            get_step,
            origin=origin,
            page=page,
            spec=spec,
            marker=marker,
            users=users,
            seconds=seconds,
            p95_ms=p95_ms,
            ref=ref,
            reference=reference,
            candidate=candidate,
            key=key,
            repeated=repeated,
            database=database,
            table_key=table_key,
            workers=workers,
            save=True,
        )
    except FileExistsError as exc:
        raise typer.BadParameter(
            "testos.json exists. Review it before creating another plan."
        ) from exc
    except (*agent_kit.ERRORS, csv.Error) as exc:
        raise typer.BadParameter(
            "Check the objective, local scope, GET index, driver limits or reference."
        ) from exc
    typer.echo(json.dumps(result))
    if not result["saved"]:
        raise typer.Exit(2)


def resolve_pick(guide: Row, pick: str) -> Row:
    matches = [item["arguments"] for item in guide["actions"] if item["pick"] == pick]
    if len(matches) != 1:
        raise ValueError("Rediscover the project options")
    return dict(matches[0])


def selection(
    link: connection.Connection,
    objective: str = "auto",
    get_step: int | None = None,
    operations: list[int] | None = None,
    asset: str | None = None,
    parallel_step: int | None = None,
    rule: int | None = None,
    target: int | None = None,
    recipe: str | None = None,
    pick: str | None = None,
) -> tuple[Row, Row]:
    """Resolve only the local operator's reviewed origin. Never expose routes over stdio."""
    if pick is not None:
        if objective != "auto" or any(
            v is not None
            for v in (get_step, operations, asset, parallel_step, rule, target, recipe)
        ):
            raise ValueError("Use a discovered pick alone")
        args = resolve_pick(link.inspect_project()["guide"], pick)
        if args.get("objective") == "journey" and "asset" in args:
            raise ValueError("Review the inline recipe before proposing a journey")
        return selection(link, **args)
    root = link.bound_project()
    step = get_step
    if objective == "delivery_sources":
        from .delivery_draft import proposal as source_proposal

        if any(v is not None for v in (get_step, parallel_step, rule, target, recipe)):
            raise ValueError("Only catalog and column positions supported")
        return source_proposal(root, asset, operations), {}
    if (
        (recipe is not None and (objective != "journey" or asset is None))
        or (rule is not None and objective != "requirement")
        or (
            asset is not None
            and recipe is None
            and objective not in {"regression", "reuse", "interact", "expand", "pack"}
        )
        or (target is not None and objective != "examples")
        or (
            operations is not None
            and objective not in ("flow", "sequence", "interact", "expand", "pack")
        )
        or (parallel_step is not None and objective != "sequence")
        or (step is not None and objective not in {"api", "web"})
    ):
        raise ValueError("Unrelated arguments")
    from . import monitors

    if monitors.is_monitor(objective):
        return monitors.proposal(root, objective)
    if objective == "pack":
        from .check_pack import propose as pack_proposal

        return pack_proposal(root, asset, operations)
    if objective == "trace":
        from .trace_check import Limits, perform

        path = root / "testos.json"
        try:
            plan = Limits.model_validate(read(path))
            if plan.kind in ("mujoco", "sweep"):
                from .capability_catalog import compatibility, registry

                if not compatibility(registry().spec("mujoco_trace"))["compatible"]:
                    return dict(
                        objective=objective,
                        status="NEEDS_INPUT",
                        missing=["compatible_mujoco_runtime"],
                        execution="NOT_RUN",
                        release="UNDECIDED",
                    ), {}
            preview = perform(path, link.root / "preview", None, None, None)
        except agent_kit.ERRORS:
            return dict(
                objective=objective,
                status="NEEDS_INPUT",
                missing=["operator_trace_plan_and_files"],
                execution="NOT_RUN",
                release="UNDECIDED",
            ), {}
        return dict(
            objective=objective,
            status="DRAFT",
            missing=[],
            kind=plan.kind,
            scope=preview["digest"],
            execution="NOT_RUN",
            release="UNDECIDED",
        ), plan.model_dump()
    if objective == "journey":
        from .journey import proposed

        return proposed(link, recipe, asset)[0], {}
    if objective == "contract":
        from .rule_check import propose as contract_proposal

        return contract_proposal(link)
    if objective == "reuse":
        from .agent_guide import reuse

        return reuse(link, asset)[0], {}
    if objective == "examples":
        from .example_plan import propose as propose_examples

        return propose_examples(root, target)
    if objective in ("changes", "requirement"):
        from .project_scope import draft as scoped_draft

        return scoped_draft(link, objective, rule)
    if objective in ("rabbitmq", "kafka"):
        from .brokers import proposal as broker_proposal

        return broker_proposal(root, "rabbitmq" if objective == "rabbitmq" else "kafka")
    if objective in ("queue", "eventual"):
        from .async_observation import proposal as observation_proposal

        return observation_proposal(root, "queue" if objective == "queue" else "eventual")
    if objective == "regression":
        from .agent_memory import review

        memory, _ = review(link)
        record = next((x for x in memory["regressions"] if x["id"] == asset), None)
        if not record:
            raise ValueError("Select a verified asset")
        return dict(
            status="DRAFT",
            objective=objective,
            asset=asset,
            scope=record,
            execution="NOT_RUN",
            release="UNDECIDED",
            next_step="Ask the operator to open TestOS-Review.",
        ), {}
    if objective in ("flow", "sequence"):
        from .flow_draft import proposal

        return proposal(link, operations, objective, parallel_step)
    if objective in {"discover", "expand", "interact"}:
        from .agent_browser import propose_browser

        return propose_browser(link, objective, operations, asset)
    path = link.root / "target.json"
    origin = ""
    if path.exists() and objective in ("api", "web", "ui", "auto"):
        entry = read(path)
        if entry["connection"] != link.pin:
            raise ValueError("Different connection")
        if objective == "auto":
            objective = propose(root, objective)["objective"]
        if objective in ("api", "web", "ui"):
            origin = entry["origin"]
    draft: Row = {}
    result = propose(root, objective, step, origin=origin, preview=draft)
    if draft:
        pin = fingerprint([link.pin, objective, step, draft])
        result.update(
            selection=f"{objective}-{step or 0}-{pin}",
            plan=fingerprint(draft),
            next_step="Open TestOS-Review or testos review-next for local confirmation.",
        )
    if objective == "auto" and not result["candidates"]:
        from .example_plan import propose as propose_inputs

        example_draft = propose_inputs(root, None)
        if example_draft[0]["choices"]:
            return example_draft
    if result["missing"]:
        result["next_step"] = (
            "Choose a specific objective first."
            if objective == "auto"
            else "Open TestOS-Review. Keep credentials and inputs local."
        )
    return result, draft


def review_plan(
    selection_id: str,
    connection_path: Path | None = typer.Option(None, "--connection"),
    confirm: bool = False,
) -> None:
    """Reconstruct a proposed local plan. Only --confirm prompts to save and approve once."""
    try:
        link = connection.operator(connection_path)
        objective, index, _ = selection_id.split("-")
        proposal, plan = selection(link, objective, int(index) or None)
        if not plan or proposal.get("selection") != selection_id:
            raise ValueError("Selection changed")
        typer.echo(
            json.dumps(
                dict(
                    plan=plan,
                    review=proposal["review"],
                    fingerprint=proposal["plan"],
                    execution="NOT_RUN",
                ),
                indent=2,
            )
        )
        if not confirm:
            return
        typer.confirm(
            "Save this exact plan for a separate approval review?", default=False, abort=True
        )
        path = link.project / ("testos-" + proposal["plan"] + ".json")
        if not os.path.lexists(path):
            write(path, plan)
        if path.resolve(strict=True) != path or fingerprint(read(path)) != proposal["plan"]:
            raise ValueError("Saved plan changed")
        typer.echo(json.dumps(connection.publish(link, path, False, None, True)))
    except agent_kit.ERRORS as exc:
        raise typer.BadParameter(
            "Check the local connection, selection and reviewed project scope."
        ) from exc
