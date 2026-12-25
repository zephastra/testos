"""Preview then run a bounded exploration over an existing loopback discovery map."""

import json
import re
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import typer
from testos_contracts import AgentActionOutcome, AuditEvent, ToolExecutionRecord
from testos_gui.affordance import KINDS
from testos_gui.dependencies import MAX_EDGES, OPENERS, Dependency
from testos_gui.exercises import Exercise
from testos_gui.tour import STATIC_KINDS, Tour, static_kind
from testos_gui.view_context import ViewContext
from testos_kernel.field_review import facts, findings
from testos_kernel.ui_explore import GOALS, coverage, describe, gaps_for, path_summary, window
from testos_kernel.ui_prerequisites import compare_prerequisites, review_commands
from testos_policy.tools import ToolExecutor, tool_result_digest

from . import form_agent
from .explorer_choice import config, decide
from .field_advice import advice, analyze
from .form_context import capture_context
from .guided import Reads
from .local_api import decode
from .local_retest import read, write
from .project_scan import fingerprint
from .ui_map import changes, load_map
from .ui_tour import execute, pin_map, signature
from .ui_vision import environment_model

Row = dict[str, Any]


def scope(
    folder: Path,
    sha: str,
    limit: int,
    goal: str,
    model: Row | None,
    follow: str = "",
    *,
    fields: bool = False,
    review: str = "",
    verifying: bool = False,
    path_depth: int = 0,
    anonymous_agent_forms: bool = False,
) -> tuple[Tour, Row]:
    if (fields or review) and (goal != "forms" or model is not None):
        raise ValueError("Field notes only accompany deterministic form trials")
    if follow and goal != "paths":
        raise ValueError("Follow an approved prerequisite history using paths")
    if goal == "paths" and model is not None:
        raise ValueError("Dependency exploration uses offline observations")
    paths = goal == "paths"
    if paths:
        goal = "mixed"
    plan, data = load_map(folder, sha)
    if plan.view_context and (not paths or follow):
        raise ValueError("Review a single view using root paths")
    if (
        goal not in GOALS
        or type(limit) is not int
        or not 1 <= limit <= 120
        or not plan.discover
        or plan.session
        or plan.toggles
        or plan.pixels
        or (plan.axe and not (anonymous_agent_forms and goal == "forms" and model is None))
        or len(data["runs"]) != 1
        or data["gaps"]
        or data["runs"][0]["unreached"]
        or any(not any(static_kind(asset, k) for k in STATIC_KINDS) for asset in plan.assets)
    ):
        raise ValueError("Expected a complete local discovery map and a supported goal and budget")
    if not verifying:
        pin_map(plan)
    run = data["runs"][0]
    pages = describe(run)
    actions: list[Row] = []
    seen = set()
    other: set[tuple[int, int]] = set()
    for node, page in zip(run["nodes"], pages, strict=True):
        state = node["state"]
        if node["gaps"] or node["navigation"] != "loaded" or len(state.get("candidates", [])) > 30:
            raise ValueError("Incomplete discovery")
        options = [decode(raw.encode()) for raw in state.get("candidates", [])]
        if plan.axe and state["axe"].get("label_controls") is None:
            raise ValueError("Repeat accessibility discovery to bind labels to controls")
        if any(op.get("kind") in KINDS for op in options):
            raise ValueError("Expected a classified gesture")
        for index, hint in enumerate(state.get("affordances", [])):
            kind = hint.get("kind")
            if kind == "nav_toggle" and (not paths or not plan.navigation_pairs):
                continue
            if plan.axe or kind not in KINDS or kind not in GOALS[goal]:
                continue
            if kind == "link" and state["items"][index][2] < 0:
                continue
            options.append(
                dict(
                    kind=kind,
                    ordinal=index,
                    digest=hint["digest"],
                    path=plan.pages[page["page"]],
                    test_id=f"{kind}-{index}",
                    expect="restore",
                )
            )
        for sample in options:
            if sample.get("kind") not in GOALS[goal]:
                if sample.get("kind") in GOALS["mixed"] | GOALS["attachments"]:
                    other.add((node["page"], sample["ordinal"]))
                continue
            op = Exercise.model_validate(sample, strict=True)
            key = (page["page"], op.ordinal)
            if (
                op.path != plan.pages[page["page"]]
                or op.expect != "restore"
                or key in seen
                or op.ordinal >= len(state["items"])
                or state["items"][op.ordinal][3]
            ):
                raise ValueError("Inconsistent control")
            seen.add(key)
            actions.append(
                dict(
                    id=f"c{len(actions) + 1}",
                    page=page["page"],
                    kind=op.kind,
                    ordinal=op.ordinal,
                    required=any(op.ordinal in g["required"] for g in page["groups"]),
                    guard=page["state"],
                    op=op.model_dump(),
                )
            )
            if plan.axe:
                actions[-1]["label_guard"] = op.ordinal in state["axe"]["label_controls"]
            if op.kind == "link":
                target = state["items"][op.ordinal][2]
                destination = next((p for p in pages if p["page"] == target), None)
                if not destination:
                    raise ValueError("Unknown destination")
                actions[-1]["landing"] = dict(path=plan.pages[target], state=destination["state"])
    draft = dict(
        protocol="ui.explore/2",
        cycles=[r.model_dump() for r in plan.cycles],
        excluded=gaps_for(run, actions, other),
        source=folder.name,
        sha=sha,
        location=fingerprint(str(folder.resolve())),
        discovery=signature(plan, False),
        origin=plan.origin,
        paths=plan.pages,
        assets=plan.assets,
        dynamic_text=[r.model_dump() for r in plan.dynamic_text],
        resources=[r.model_dump() for r in plan.resource_pins],
        pages=pages,
        goal=goal,
        limit=limit,
        decisions=config(model, limit),
        actions=actions,
        findings=data["findings"],
        effect="One GET per selected local link plus its reviewed assets. Other gestures offline. "
        "No submit or business verdict.",
    )

    if paths:
        if follow:
            actions = continuations(folder, sha, follow, path_depth)
        else:
            other.update((a["page"], a["ordinal"]) for a in actions if a["kind"] not in OPENERS)
            actions = [dict(a, chain=[]) for a in actions if a["kind"] in OPENERS]
            if plan.icon_menus:
                next_icon_id = len(seen) + 1
                for node in run["nodes"]:
                    state = node["state"]
                    icons = state.get("menu_icons", [])
                    if not isinstance(icons, list) or len(icons) > 12:
                        raise ValueError("Invalid menu inventory")
                    seen_icons: set[int] = set()
                    for icon in icons:
                        index = icon["index"]
                        links = icon["links"]
                        if (
                            type(index) is not int
                            or not 0 <= index < 100
                            or index in seen_icons
                            or not isinstance(links, list)
                            or not 2 <= len(links) <= 30
                            or not all(
                                type(i) is int
                                and 0 <= i < state["total"] <= 500
                                and state["items"][i][0] == "a"
                                and state["affordances"][i].get("reason") == "hidden"
                                for i in links
                            )
                            or links != sorted(set(links))
                        ):
                            raise ValueError("Expected a known hidden link group")
                        seen_icons.add(index)
                        op = Exercise(
                            path=plan.pages[node["page"]],
                            test_id=f"icon_menu-{index}",
                            kind="icon_menu",
                            ordinal=index,
                            digest=icon["digest"],
                            expect="restore",
                        )
                        actions.append(
                            dict(
                                id=f"c{next_icon_id}",
                                kind=op.kind,
                                page=node["page"],
                                ordinal=None,
                                required=False,
                                guard=state["surface"]["state"],
                                op=op.model_dump(),
                                chain=[],
                                hidden_links=links,
                            )
                        )
                        next_icon_id += 1
        if plan.view_context:
            view = ViewContext.model_validate(run["nodes"][0]["state"]["view_context"])
            view_guard = view.signature()
            actions = [a for a in actions if a["kind"] in ("multi", "icon_menu")]
            for a in actions:
                a["view_guard"] = view_guard
                a["context_counts"] = view.clue(a["kind"], a["op"]["ordinal"])
            actions = [a for a in actions if a["context_counts"]]
            draft["view"] = dict(revision=plan.data_revision, query_sha256=plan.view_query_sha256)
        cost = 1 + len(actions[0]["chain"]) if actions else 1
        if cost * limit > 120:
            raise ValueError("Reduce replay budget")
        draft.update(
            protocol="ui.paths/1",
            goal="paths",
            follow=follow,
            actions=actions,
            max_gestures=limit * cost,
            excluded=gaps_for(run, [a for a in actions if a["ordinal"] is not None], other),
            effect="Offline gestures after loading the registered page. "
            "Replay only the listed paths. Newly exposed controls require another approval.",
        )
        if any(a["op"]["kind"] == "nav_toggle" for a in actions):
            draft["effect"] += (
                " Includes adjacent navigation controls inferred from structure."
                " Check collapse, visibility and reopening on an isolated copy only."
            )
        if any(a["kind"] == "icon_menu" for a in actions):
            draft["effect"] += (
                " Includes unverified column icons on an isolated copy. Click the selected icon"
                " offline and dismiss via a synthetic body click. No menu entry is activated."
            )
    if fields or review:
        draft["field_review"] = analyze(folder, draft, facts(run, actions), review)
    if len(json.dumps(draft).encode()) > 1_000_000:
        raise ValueError("Reduce the approved discovery scope")
    return plan, draft


def continuations(folder: Path, sha: str, ref: str, depth: int = 0) -> list[Row]:
    if depth >= MAX_EDGES:
        raise ValueError("Dependency depth limit")
    rid, _, digest = ref.partition(":")
    parent = verify_report(folder, sha, rid, digest, depth + 1)
    if parent["protocol"] not in ("ui.paths/1", "ui.agent-session/1") or parent["reason"] not in (
        "exhausted",
        "budget",
        "scope_limit",
    ):
        raise ValueError("Require a restored prerequisite observation")
    approved = read(folder.absolute().parent / rid / "approval.json")["plan"]
    token = rid.removeprefix("explore-")
    if approved["goal"] != "paths" or parent["approval"] != token + "." + fingerprint(
        [token, approved]
    ):
        raise ValueError("Expected an approved prerequisite plan")
    by_id = {a["id"]: a for a in approved["actions"]}
    next_actions: list[Row] = []
    for item in parent["history"]:
        root = by_id[item["id"]]
        if (
            item["result"] != "PASS"
            or not item["operated"]
            or not item["recovered"]
            or len(root["chain"]) >= MAX_EDGES
        ):
            raise ValueError("No verified path or path too deep")
        seen = {root["op"]["ordinal"], *(e["original"] for e in root["chain"])}
        for entry in item["trail"][-1]["available"]:
            edge = Dependency.model_validate(entry)
            if edge.original is not None and edge.original in seen:
                continue
            next_actions.append(
                dict(
                    root,
                    id=f"c{len(next_actions) + 1}",
                    kind=edge.target.kind,
                    ordinal=edge.original,
                    required=edge.required,
                    chain=[*root["chain"], entry],
                )
            )
    return next_actions


def prepared(
    folder: Path,
    sha: str,
    limit: int,
    goal: str,
    model: Row | None,
    follow: str,
    fields: bool,
    review: str,
    agent_context: str,
    with_image: bool,
    focus: str,
    resume_agent: str = "",
    *,
    verifying: bool = False,
    legacy: bool = False,
) -> tuple[Tour, Row, form_agent.Agent | None]:
    if not agent_context:
        if with_image or focus != "any" or resume_agent:
            raise ValueError("Choose form-agent mode first")
        plan, draft = scope(folder, sha, limit, goal, model, follow, fields=fields, review=review)
        return plan, draft, None
    if model is None or goal != "forms" or follow or fields or review:
        raise ValueError("The agent requires a separate forms model grant")
    plan, draft = scope(folder, sha, limit, goal, None, fields=True, verifying=verifying)
    agent = form_agent.attach(folder, draft, model, agent_context, with_image, focus, legacy=legacy)
    if resume_agent:
        rid, _, digest = resume_agent.partition(":")
        parent = verify_report(folder, sha, rid, digest, depth=1)
        old = read(folder.absolute().parent / rid / "approval.json")["plan"]
        if (
            legacy
            or parent["protocol"] not in (form_agent.LEGACY, form_agent.PROTOCOL)
            or parent["reason"] not in ("budget", "invalid_or_unavailable_decision")
            or not parent["history"]
            or len(parent["history"]) + limit > 6
            or any(
                old["agent"][k] != draft["agent"][k]
                for k in ("ref", "image", "focus", "fields_sha")
            )
            or old["actions"] != draft["actions"]
        ):
            raise ValueError("Require a verified, matching first pass")
        remaining = draft["actions"]
        for item in parent["history"]:
            if item["result"] != "PASS" or not item["operated"] or not item["recovered"]:
                raise ValueError("Unrestored form trial")
            remaining = narrow(remaining, item)
            remaining = [a for a in remaining if a["id"] != item["id"]]
        if not remaining:
            raise ValueError("No remaining approved trials")
        agent.prior.extend(agent.message([], parent["history"])["checked"])
        draft["actions"] = remaining
        draft["agent"].update(resume=resume_agent, prior=agent.prior)
    return plan, draft, agent


def preview(
    folder: Path,
    sha: str,
    limit: int,
    goal: str,
    model: Row | None,
    follow: str = "",
    *,
    fields: bool = False,
    review: str = "",
    agent_context: str = "",
    with_image: bool = False,
    focus: str = "any",
    resume_agent: str = "",
) -> Row:
    _, plan, agent = prepared(
        folder,
        sha,
        limit,
        goal,
        model,
        follow,
        fields,
        review,
        agent_context,
        with_image,
        focus,
        resume_agent,
    )
    token = uuid4().hex
    result = dict(
        plan, approval=token + "." + fingerprint([token, plan]) if plan["actions"] else None
    )
    if agent:
        result["sharing"] = dict(
            fields=agent.outbound,
            instruction=form_agent.INSTRUCTION,
            viewport=agent_context.partition(":")[0] + "/viewport.png" if with_image else None,
            max_calls=limit,
            history="IDs, inferred purposes and restored check results",
        )
    return result


def child(plan: Tour, a: Row, review: Row | None = None) -> Tour:
    trial = None
    if review:
        note = next(f for f in review["fields"] if f["id"] == a["id"])
        if "hint" in note:
            trial = dict(hint=note["hint"], recipe=note.get("recipe"))
            if "caption_sha" in note:
                trial["caption_sha"] = note["caption_sha"]
    return Tour.model_validate(
        dict(
            plan.model_dump(),
            pages=[plan.pages[a["page"]]],
            max_pages=1,
            depth=0,
            guard=a["guard"],
            label_guard=a.get("label_guard"),
            view_guard=a.get("view_guard"),
            landing=a.get("landing"),
            chain=a.get("chain"),
            cycles=[r.model_dump() for r in plan.cycles if r.path == plan.pages[a["page"]]],
            dynamic_text=[
                r.model_dump() for r in plan.dynamic_text if r.path == plan.pages[a["page"]]
            ],
            field_trial=trial,
            toggles=[a["op"]],
        )
    )


def inspect_result(plan: Tour, folder: Path, sha: str) -> Row:
    checked, data = load_map(folder, sha)
    if plan != checked or len(data["runs"][0]["nodes"]) != 1:
        raise ValueError("Unexpected observation")
    node = data["runs"][0]["nodes"][0]
    state = node["state"]
    checks = state.get("checks", [])
    op = plan.toggles[0]
    check = checks[0] if len(checks) == 1 else {}
    if plan.field_trial and check.get("result") == "PASS":
        trial = plan.field_trial
        if (
            trial.hint.model_dump(exclude_none=True) not in state.get("field_hints_v1", [])
            or check.get("expected", {}).get("recipe") != trial.recipe
            or trial.recipe
            and not all(
                check.get("actual", {}).get(k) is True for k in ("changed", "valid", "restored")
            )
        ):
            raise ValueError("Missing field evidence")
    passed = (
        not data["gaps"]
        and not node["gaps"]
        and isinstance(op, Exercise)
        and check.get("kind") == op.kind
        and check.get("ordinal") == op.ordinal
        and check.get("executed") is True
        and check.get("result") == "PASS"
        and check.get("before") == plan.guard == check.get("after")
        and state.get("fresh_state") is True
        and op.digest in state.get("fresh_candidates", [])
    )
    return dict(
        run=folder.name,
        sha=sha,
        result="PASS" if passed else "FAIL" if check.get("result") == "FAIL" else "UNTESTED",
        operated=check.get("executed") is True,
        recovered=state.get("fresh_state") is True,
        fresh=state.get("fresh_candidates", []),
        gaps=node["gaps"],
        findings=data["findings"],
        **(dict(trail=check.get("trail", [])) if plan.chain is not None else {}),
    )


def start_run(folder: Path, draft: Row, approval: str) -> Path:
    """Claim a reviewed plan once, before any browser interaction."""
    token = approval.partition(".")[0]
    if (
        not re.fullmatch("[a-f0-9]{32}", token)
        or not draft["actions"]
        or approval != token + "." + fingerprint([token, draft])
    ):
        raise ValueError("Review the exact plan before exploring")
    root = folder.parent / ("explore-" + token)
    root.mkdir()
    write(root / "approval.json", dict(plan=draft, approval=approval))
    return root


def observe_action(root: Path, prefix: str, frozen: Tour, action: Row) -> Row:
    """Both built-in and external agents use the pinned browser and the same evidence."""
    output, _, digest = execute(frozen, root, "")
    write(root / (prefix + "-archive.json"), dict(run=output.name, sha=digest))
    audit = Reads(root, {"inspect_result": lambda: inspect_result(frozen, output, digest)})
    return dict(
        id=action["id"],
        kind=action["kind"],
        required=action["required"],
        page=action["page"],
        audit=audit.id,
        **audit.read("inspect_result"),
    )


def explore_map(
    folder: Path,
    sha: str,
    limit: int,
    goal: str,
    model: Row | None,
    approval: str,
    follow: str = "",
    *,
    fields: bool = False,
    review: str = "",
    agent_context: str = "",
    with_image: bool = False,
    focus: str = "any",
    resume_agent: str = "",
) -> Row:
    plan, draft, agent = prepared(
        folder,
        sha,
        limit,
        goal,
        model,
        follow,
        fields,
        review,
        agent_context,
        with_image,
        focus,
        resume_agent,
    )
    turns: list[Row] = []
    root = start_run(folder, draft, approval)
    history: list[Row] = []
    actions = draft["actions"]
    reason = "budget"
    decisions = 0
    for turn in range(limit):
        offered = window(actions, history)
        if not offered:
            reason = "exhausted" if len(history) == len(draft["actions"]) else "scope_limit"
            break
        prefix = f"{turn + 1:03}"
        write(
            root / (prefix + "-offer.json"),
            dict(offered=[a["id"] for a in offered], history=fingerprint(history)),
        )
        decisions += 1
        trial = None
        if agent:
            turn_record = agent.turn(root / (prefix + "-agent.json"), offered, history, model)
            turns.append(turn_record)
            if "error" in turn_record:
                reason = "invalid_or_unavailable_decision"
                break
            choice = turn_record["reply"]["action"]
            trial = agent.trial(turn_record["reply"], offered)
        else:
            try:
                choice = decide("mixed" if goal == "paths" else goal, offered, history, model)
            except ValueError:
                reason = "invalid_or_unavailable_decision"
                break
        write(root / (prefix + "-choice.json"), dict(choice=choice))
        if choice == "stop":
            reason = "stopped"
            break
        action = next(a for a in offered if a["id"] == choice)
        frozen = child(plan, action, dict(fields=[trial]) if trial else draft.get("field_review"))
        try:
            item = observe_action(root, prefix, frozen, action)
        except Exception:
            reason = "missing_evidence"
            break
        if trial:
            item["trial"] = trial
        history.append(item)
        write(root / (prefix + "-check.json"), item)
        if item["result"] != "PASS":
            reason = "failed" if item["result"] == "FAIL" else "incomplete"
            break
        actions = narrow(actions, item)
    report = summarize(draft, history, reason, approval, root.name, decisions if model else 0)
    if agent:
        form_agent.finish(report, turns)
    if goal == "paths":
        report.update(path_summary(draft, history, report["discovered"]))
    write(root / "report.json", report)
    return dict(report, report_sha=fingerprint(report))


def summarize(
    draft: Row, history: list[Row], reason: str, approval: str, run_id: str, decisions: int
) -> Row:
    verified = sum(x["result"] in ("PASS", "FAIL") for x in history)
    discovered = sum(p["controls"] for p in draft["pages"])
    if len(history) == len(draft["actions"]) and reason == "budget":
        reason = "exhausted"
    report = dict(
        protocol=draft["protocol"],
        source=draft["sha"],
        approval=approval,
        id=run_id,
        reason=reason,
        status="OBSERVED" if reason == "exhausted" else "INCOMPLETE",
        discovered=discovered,
        eligible=len(draft["actions"]),
        verified=verified,
        unverified=discovered - verified,
        operated=sum(x["operated"] for x in history),
        failed=sum(x["result"] == "FAIL" for x in history),
        model_decisions=decisions,
        excluded=draft["excluded"],
        remaining=[
            a["id"]
            for a in draft["actions"]
            if not any(x["id"] == a["id"] and x["result"] in ("PASS", "FAIL") for x in history)
        ],
        history=history,
    )
    if "field_review" in draft:
        report["field_results"] = findings(draft["field_review"], history)
    return report


def check_receipt(root: Path, item: Row, observed: Row, tool: str = "inspect_result") -> None:
    audit_id = item["audit"]
    if not re.fullmatch("[a-f0-9]{32}", audit_id):
        raise ValueError("Invalid audit reference")
    directory = root / "agent-audit" / audit_id
    receipts = list(directory.glob("*.json"))
    if directory.is_symlink() or directory.is_junction() or len(receipts) != 1:
        raise ValueError("Missing tool record")
    receipt = read(receipts[0])
    record = ToolExecutionRecord.model_validate(receipt["record"])
    audit = AuditEvent.model_validate(receipt["audit"])
    expected = ToolExecutor().audit_event(record)
    if (
        record.invocation_id != receipts[0].stem
        or record.tool_name != tool
        or record.status != "SUCCEEDED"
        or record.outcome != AgentActionOutcome.ALLOW
        or record.resource is None
        or record.resource.id != audit_id
        or record.tenant_id != "local"
        or record.agent_principal_id != "planner"
        or record.result_digest != tool_result_digest(observed)
        or audit != expected.model_copy(update={"occurred_at": audit.occurred_at})
    ):
        raise ValueError("Inconsistent tool evidence")


def verify_report(folder: Path, sha: str, run_id: str, report_sha: str, depth: int = 0) -> Row:
    """Read a sealed history offline. Never issue approval, launch a browser or load a model."""
    if not re.fullmatch("explore-[a-f0-9]{32}", run_id):
        raise ValueError("Invalid history ID")
    root = folder.absolute().parent / run_id
    if root.is_symlink() or root.is_junction():
        raise ValueError("Invalid report directory")
    report = read(root / "report.json")
    if fingerprint(report) != report_sha or report["id"] != run_id or report["source"] != sha:
        raise ValueError("Report changed")
    plan, _ = load_map(folder, sha)
    approval = read(root / "approval.json")
    draft = approval["plan"]
    token = run_id.removeprefix("explore-")
    if (
        report["approval"] != approval["approval"]
        or approval["approval"] != token + "." + fingerprint([token, draft])
        or draft["sha"] != sha
        or draft["source"] != folder.name
        or draft["discovery"] != signature(plan, False)
    ):
        raise ValueError("Source or grant changed")
    if draft.get("protocol") != report["protocol"]:
        raise ValueError("Unexpected report version")
    if draft["protocol"] == "ui.agent-session/1":
        from .ui_agent import replay

        return replay(folder, root, draft, approval["approval"], report, report_sha, depth)
    agent = None
    turns: list[Row] = []
    if draft["protocol"] in (form_agent.LEGACY, form_agent.PROTOCOL):
        cfg, mode = draft["decisions"], draft["agent"]
        if depth and mode.get("resume"):
            raise ValueError("Nested resumption is not permitted")
        _, original, agent = prepared(
            folder,
            sha,
            draft["limit"],
            "forms",
            dict(url=cfg["base"], model=cfg["model"], revision=cfg["revision"]),
            "",
            False,
            "",
            mode["ref"],
            mode["image"],
            mode["focus"],
            mode.get("resume", ""),
            verifying=True,
            legacy=draft["protocol"] == form_agent.LEGACY,
        )
        if not agent or fingerprint(original) != fingerprint(draft):
            raise ValueError("Agent context or approval changed")
    if "field_review" in draft or "field_results" in report:
        _, original = scope(
            folder,
            sha,
            draft["limit"],
            "forms",
            None,
            fields=True,
            review=draft["field_review"]["review"],
            verifying=True,
        )
        if fingerprint(original) != fingerprint(draft):
            raise ValueError("Field review changed")
    if report["protocol"] == "ui.paths/1":
        if plan.view_context:
            _, original = scope(folder, sha, draft["limit"], "paths", None, verifying=True)
            if fingerprint(original) != fingerprint(draft):
                raise ValueError("View observations changed")
        if draft["follow"] and draft["actions"] != continuations(
            folder, sha, draft["follow"], depth
        ):
            raise ValueError("Prerequisite history changed")
        if not draft["follow"] and any(a["chain"] for a in draft["actions"]):
            raise ValueError("Missing prerequisite history")
        metrics = path_summary(draft, report["history"], sum(p["controls"] for p in draft["pages"]))
        if any(report.get(k) != v for k, v in metrics.items()):
            raise ValueError("Changed path summary")
    actions = draft["actions"]
    history: list[Row] = []
    for index, item in enumerate(report["history"], 1):
        prefix = f"{index:03}"
        offered = window(actions, history)
        if (
            index > draft["limit"]
            or any(x["result"] != "PASS" for x in history)
            or read(root / (prefix + "-offer.json"))
            != dict(offered=[a["id"] for a in offered], history=fingerprint(history))
            or read(root / (prefix + "-choice.json")) != {"choice": item["id"]}
            or read(root / (prefix + "-archive.json")) != dict(run=item["run"], sha=item["sha"])
            or read(root / (prefix + "-check.json")) != item
            or not re.fullmatch("tour-[a-f0-9]{32}", item["run"])
        ):
            raise ValueError("Decision record changed")
        chosen = next((a for a in offered if a["id"] == item["id"]), None)
        if chosen is None:
            raise ValueError("Choice outside approval")
        trial = None
        if agent:
            turn_record = agent.turn(root / (prefix + "-agent.json"), offered, history)
            turns.append(turn_record)
            if turn_record.get("reply", {}).get("action") != item["id"]:
                raise ValueError("Inconsistent form decision")
            trial = agent.trial(turn_record["reply"], offered)
        observed = inspect_result(
            child(plan, chosen, dict(fields=[trial]) if trial else draft.get("field_review")),
            root / item["run"],
            item["sha"],
        )
        if item != {
            **{k: chosen[k] for k in ("id", "page", "required", "kind")},
            "audit": item["audit"],
            **({"trial": trial} if trial else {}),
            **observed,
        }:
            raise ValueError("Observation changed")
        check_receipt(root, item, observed)
        history.append(item)
        actions = narrow(actions, item)
    if "field_review" in draft:
        if not history:
            raise ValueError("No field evidence")
        if history[-1]["result"] != "PASS":
            reason = "failed" if history[-1]["result"] == "FAIL" else "incomplete"
        elif len(history) == draft["limit"] or len(history) == len(draft["actions"]):
            reason = "budget"
        elif not window(actions, history):
            reason = "scope_limit"
        else:
            raise ValueError("Incomplete field history")
        expected = summarize(draft, history, reason, approval["approval"], run_id, 0)
        if fingerprint(expected) != report_sha:
            raise ValueError("Field results do not match the observed history")
    if report["reason"] == "missing_evidence":
        raise ValueError("Unverified browser outcome")
    if report["reason"] in ("stopped", "invalid_or_unavailable_decision"):
        prefix = f"{len(history) + 1:03}"
        if read(root / (prefix + "-offer.json")) != dict(
            offered=[a["id"] for a in window(actions, history)], history=fingerprint(history)
        ):
            raise ValueError("Missing final offer")
        if report["reason"] == "stopped" and read(root / (prefix + "-choice.json")) != {
            "choice": "stop"
        }:
            raise ValueError("Missing stop")
    if agent:
        reason = report["reason"]
        if reason in ("stopped", "invalid_or_unavailable_decision"):
            last = agent.turn(
                root / (f"{len(history) + 1:03}-agent.json"), window(actions, history), history
            )
            if reason == "stopped" and last.get("reply", {}).get("action") != "stop":
                raise ValueError("Inconsistent stop")
            if reason != "stopped" and "error" not in last:
                raise ValueError("Missing model error")
            turns.append(last)
        elif history and history[-1]["result"] != "PASS":
            reason = "failed" if history[-1]["result"] == "FAIL" else "incomplete"
        elif len(history) == draft["limit"] or len(history) == len(draft["actions"]):
            reason = "budget"
        elif not window(actions, history):
            reason = "scope_limit"
        else:
            raise ValueError("Incomplete agent history")
        expected = summarize(draft, history, reason, approval["approval"], run_id, len(turns))
        form_agent.finish(expected, turns)
        if fingerprint(expected) != report_sha:
            raise ValueError("Agent summary changed")
    return dict(report, report_sha=report_sha)


def narrow(actions: list[Row], item: Row) -> list[Row]:
    # A fresh observation can narrow the grant, never expand it.
    return [a for a in actions if a["page"] != item["page"] or a["op"]["digest"] in item["fresh"]]


def verified_batches(folder: Path, sha: str, refs: list[str]) -> list[tuple[Row, Row]]:
    if not 1 <= len(refs) <= 16 or len(set(refs)) != len(refs):
        raise ValueError("Provide distinct run IDs and saved digests")
    batches = []
    for ref in refs:
        rid, _, digest = ref.partition(":")
        report = verify_report(folder, sha, rid, digest)
        if report["protocol"] not in (
            "ui.explore/2",
            "ui.paths/1",
            "ui.agent-session/1",
            form_agent.LEGACY,
            form_agent.PROTOCOL,
        ):
            raise ValueError("Use individual verification for older reports")
        draft = read(folder.absolute().parent / rid / "approval.json")["plan"]
        token = rid.removeprefix("explore-")
        if report["approval"] != token + "." + fingerprint([token, draft]):
            raise ValueError("Approval changed during review")
        batches.append((draft, report))
    return batches


def coverage_report(
    folder: Path,
    sha: str,
    refs: list[str],
    *,
    reference: Row | None = None,
    review_gaps: bool = False,
    previous: tuple[Path, str, list[str]] | None = None,
) -> Row:
    """Combine verified histories only for this exact source, without opening the application."""
    plan, data = load_map(folder, sha)
    batches = verified_batches(folder, sha, refs)
    # A caller can append later batches without changing the baseline it already measured.
    result = dict(
        source=sha,
        histories=refs.copy(),
        **coverage(data["runs"][0], batches, review_gaps=review_gaps),
    )
    if reference is not None:
        result["comparison"] = form_agent.compare(batches, reference)
    if review_gaps and plan.control_context:
        result["disabled_commands"] = review_commands(result["gap_review"])
    if previous:
        path, prior_sha, prior_refs = previous
        old, prior = load_map(path, prior_sha)
        if not review_gaps or data["run_id"] == prior["run_id"] or old != plan:
            raise ValueError("Compare independent discoveries of the same approved scope")
        changes(plan, data, old, prior)  # also require matching browsers and environment
        verified = verified_batches(path, prior_sha, prior_refs)
        result["prerequisites"] = dict(
            previous=prior_sha,
            histories=prior_refs.copy(),
            **compare_prerequisites(prior["runs"][0], verified, data["runs"][0], batches),
        )
    return result


def propose_fields(
    folder: Path, sha: str, limit: int, model: Row, labels: Row, approve: str = ""
) -> Row:
    _, draft = scope(folder, sha, limit, "forms", None, fields=True)
    initial = draft.pop("field_review")
    result = advice(folder, draft, initial["fields"], labels, model, approve)
    if result["status"] == "UNAVAILABLE":
        result["offline_review"] = initial
    if result["status"] == "DRAFT":
        # Model consent never grants a browser run. Return a new, separately reviewed plan.
        result.update(
            preview(folder, sha, limit, "forms", None, review=result["review"]),
            execution="NOT_RUN",
            business_result="INCONCLUSIVE",
        )
    return result


def public_aliases(path: Path, sha: str) -> Row:
    doc = read(path)
    if (
        set(doc) != {"source_sha", "labels"}
        or doc["source_sha"] != sha
        or not isinstance(doc["labels"], dict)
        or not doc["labels"]
    ):
        raise ValueError("Use aliases tied to this discovery")
    return dict(doc["labels"])


def ui_explore(
    folder: Annotated[Path, typer.Argument()],
    sha: Annotated[str, typer.Option()],
    limit: int = 4,
    goal: Annotated[
        str, typer.Option(help="mixed, forms, navigation, attachments or paths")
    ] = "mixed",
    model: Annotated[
        bool, typer.Option("--model", help="Send anonymous choices to configured vision provider")
    ] = False,
    approve: str = "",
    follow: Annotated[
        str,
        typer.Option(
            help="For paths, use the preceding ID:report_sha to preview or replay one more step"
        ),
    ] = "",
    fields: Annotated[
        bool,
        typer.Option(
            "--fields",
            help="Explain --goal forms trials. With --model, request advice only.",
        ),
    ] = False,
    labels: Annotated[
        Path | None,
        typer.Option(help="JSON with source_sha and up to ten public labels (--fields --model)."),
    ] = None,
    review: Annotated[
        str, typer.Option(help="Attach a reviewed fields-ID:sha to deterministic form trials")
    ] = "",
    purpose: Annotated[
        list[str] | None,
        typer.Option(
            "--purpose",
            help="Local sampling advice, e.g. c1=amount. Repeat for other fields. Never submits.",
        ),
    ] = None,
    resume_agent: Annotated[
        str, typer.Option(help="Previous verified agent ID:sha. Reapprove remaining fields only.")
    ] = "",
    collect_context: Annotated[
        bool,
        typer.Option(
            "--collect-context", help="Preview or approve a separate local caption capture."
        ),
    ] = False,
    agent_context: Annotated[
        str,
        typer.Option(help="Reviewed context-ID:sha or anonymous. Use with --goal forms --model."),
    ] = "",
    with_image: Annotated[
        bool,
        typer.Option(
            "--with-image", help="Opt in to a single masked viewport. Review before sending."
        ),
    ] = False,
    focus: Annotated[
        str, typer.Option(help="Prioritize a purpose such as quantity, name or any.")
    ] = "any",
    verify: Annotated[str, typer.Option(help="Verify a saved exploration ID offline")] = "",
    report_sha: str = "",
    review_gaps: Annotated[
        bool,
        typer.Option(
            "--review-gaps",
            help="Explain hidden, disabled and unreviewed controls in offline --coverage reports.",
        ),
    ] = False,
    compare_fields: Annotated[
        Path | None,
        typer.Option(help="Offline purpose reference JSON for equal-budget --coverage runs."),
    ] = None,
    histories: Annotated[
        list[str] | None,
        typer.Option(
            "--coverage", help="Repeat ID:report_sha to combine verified runs of the same source"
        ),
    ] = None,
    previous: Annotated[
        Path | None, typer.Option(help="Prior independent discovery folder")
    ] = None,
    previous_sha: str = "",
    previous_coverage: Annotated[
        list[str] | None,
        typer.Option("--previous-coverage", help="Prior ID:report_sha for offline --review-gaps"),
    ] = None,
) -> None:
    """Review an action budget on a local ui-tour discovery, then approve its exact fingerprint."""
    try:
        comparison = None
        if previous or previous_sha or previous_coverage:
            if not (previous and previous_sha and previous_coverage and review_gaps and histories):
                raise ValueError("Review both sets of histories offline")
            comparison = (previous, previous_sha, previous_coverage)
        if (compare_fields or review_gaps) and not histories:
            raise ValueError("Use offline coverage for gap review or reference labels")
        if resume_agent and not agent_context:
            raise ValueError("Resume with the original context")
        if collect_context or agent_context:
            if (
                fields
                or review
                or labels
                or follow
                or verify
                or report_sha
                or histories
                or purpose
                or goal != "forms"
                or (collect_context and (agent_context or model or focus != "any"))
            ):
                raise ValueError("Review the agent separately")
            if collect_context:
                capture, grant = scope(folder, sha, 1, goal, None)
                result = capture_context(folder, capture, grant, with_image, approve)
                typer.echo(json.dumps(result, ensure_ascii=False))
                return
        elif with_image or focus != "any":
            raise ValueError("No context specified")
        if purpose:
            if model or review or labels:
                raise ValueError("Use local purpose answers separately")
            review = "operator:" + sha + ":" + ",".join(purpose)
        if (fields or review or labels) and (
            goal != "forms"
            or follow
            or histories
            or verify
            or report_sha
            or (review and model)
            or (labels and not (fields and model))
        ):
            raise ValueError("Use fields with forms only")
        if fields and model:
            result = propose_fields(
                folder,
                sha,
                limit,
                environment_model(),
                public_aliases(labels, sha) if labels else {},
                approve,
            )
            typer.echo(json.dumps(result, ensure_ascii=False))
            if result["status"] == "UNAVAILABLE":
                raise typer.Exit(1)
            return
        if follow and (histories or verify or report_sha or model or goal != "paths"):
            raise ValueError("Follow only applies to offline path planning")
        if histories:
            if approve or model or verify or report_sha:
                raise ValueError("Offline coverage only")
            reference = read(compare_fields.absolute()) if compare_fields else None
            typer.echo(
                json.dumps(
                    coverage_report(
                        folder,
                        sha,
                        histories,
                        reference=reference,
                        review_gaps=review_gaps,
                        previous=comparison,
                    ),
                    ensure_ascii=False,
                )
            )
            return
        if verify or report_sha:
            if approve or model:
                raise ValueError("Offline only")
            result = verify_report(folder, sha, verify, report_sha)
            typer.echo(json.dumps(result, ensure_ascii=False))
            return
        provider = environment_model() if model else None
        result = (
            explore_map(
                folder,
                sha,
                limit,
                goal,
                provider,
                approve,
                follow,
                fields=fields,
                review=review,
                agent_context=agent_context,
                with_image=with_image,
                focus=focus,
                resume_agent=resume_agent,
            )
            if approve
            else preview(
                folder,
                sha,
                limit,
                goal,
                provider,
                follow,
                fields=fields,
                review=review,
                agent_context=agent_context,
                with_image=with_image,
                focus=focus,
                resume_agent=resume_agent,
            )
        )
    except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError):
        typer.echo(
            "Invalid map, model, runtime or approval. Review a fresh local discovery.", err=True
        )
        raise typer.Exit(2) from None
    typer.echo(json.dumps(result, ensure_ascii=False))
    if approve and result["status"] != "OBSERVED":
        raise typer.Exit(1)
