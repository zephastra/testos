"""Reversible UI prerequisites. A newly exposed control is a proposal, never a grant."""

import asyncio
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from testos_contracts.ui_state import Digest

from .affordance import KINDS, classify, confirmed_effect, gesture
from .exercises import SELECTOR, Exercise, discover, exercise
from .surface import EXPOSED, capture

Row = dict[str, Any]
OPENERS = frozenset(
    {
        "panel",
        "dialog_open",
        "pressed",
        "tab",
        "checkbox",
        "select",
        "radio",
        "multi",
        "nav_toggle",
        "icon_menu",
    }
)
TARGETS = (OPENERS - {"nav_toggle", "icon_menu"}) | {
    "text",
    "search",
    "textarea",
    "email",
    "number",
    "length",
    "stepped",
    "pattern",
    "time",
    "date",
}
MAX_EDGES = 2


class Dependency(BaseModel):
    """One already observed edge. Index in the live DOM may differ from the starting index."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    state: Digest
    constraints: Digest
    reason: Literal["revealed", "enabled", "inserted", "options", "constraints"]
    original: int | None = Field(ge=0, le=499)
    target: Exercise
    required: bool


# Element references and option values stay in the page. Never infer identity from
# the new ordinal when a modal inserts or reorders controls.
_FRAME = r"""selector=>{
 const all=Array.from(document.querySelectorAll(selector));
 if(all.length>500||document.querySelector('iframe,frame,[aria-busy="true"]'))return null;
 return all.map(e=>({
   e,
   visible:!e.closest('[hidden],[aria-hidden=true],[inert]')&&(__exposed__)(e),
   disabled:e.matches(':disabled')||!!e.closest('[aria-disabled=true]')||!!e.readOnly,
   limits:JSON.stringify([e.pattern,e.minLength,e.maxLength,e.min,e.max,e.step,
      !!e.required||e.getAttribute('aria-required')==='true']),
   options:e.localName==='select' ? JSON.stringify(Array.from(e.options).slice(0,101)
        .map(o=>[o.value,o.textContent,o.disabled])):null
 }));
}""".replace("__exposed__", EXPOSED)
_DELTA = """async ([start,was,now,actor])=>{
 if(!start||!was||!now||!was[actor])return null;
 const results=[];
 for(const [i,item] of now.entries()){
   if(!item.visible||item.disabled||item.e===was[actor].e)continue;
   const prev=was.find(x=>x.e===item.e);
   const original=start.findIndex(x=>x.e===item.e);
   const reason=!prev?'inserted':!prev.visible?'revealed':prev.disabled?'enabled':
     item.options!==prev.options?'options':item.limits!==prev.limits?'constraints':null;
   if(reason){
     const e=item.e;
     const key=JSON.stringify([item.options,e.pattern,e.minLength,e.maxLength,e.min,e.max,e.step]);
     const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(key));
     results.push([i,reason,original<0?null:original,
        !!e.required||e.getAttribute('aria-required')==='true',
        Array.from(new Uint8Array(hash),v=>v.toString(16).padStart(2,'0')).join('')]);
   }
 }
 return results;
}"""


async def available(
    page: Any, start: Any, prior: Any, op: Exercise, state: str, held: list[Row]
) -> list[Dependency]:
    current = await page.evaluate_handle(_FRAME, SELECTOR)
    changes = await page.evaluate(_DELTA, [start, prior, current, op.ordinal])
    await current.dispose()
    if changes is None:
        raise ValueError("Incomplete state")
    if not changes:
        return []
    hints = await classify(page, [])
    options = {
        o.ordinal: o for o in await discover(page, op.path, explore=True) if o.kind in TARGETS
    }
    edges = []
    for index, reason, original, required, constraints in changes:
        hint = hints[index]
        if hint.get("reason") not in (None, "no_safe_check"):
            if hint["reason"] in (
                "form_action",
                "button_unreviewed",
                "link_effect",
                "query",
                "external",
            ):
                held.append(
                    dict(ordinal=index, original=original, reason=reason, excluded=hint["reason"])
                )
            continue
        candidate = options.get(index)
        if hint.get("kind") in TARGETS:
            kind = hint["kind"]
            candidate = Exercise(
                path=op.path,
                test_id=f"{kind}-{index}",
                ordinal=index,
                digest=hint["digest"],
                kind=kind,
                expect="restore",
            )
        if candidate:
            edges.append(
                Dependency(
                    state=state,
                    constraints=constraints,
                    reason=reason,
                    original=original,
                    target=candidate,
                    required=required,
                )
            )
    if len(edges) > 30:
        raise ValueError("Reduce the exposed scope")
    return edges


async def settled(page: Any, probe: Any) -> str | None:
    """Only observe while waiting. Never retry a gesture or grant another read."""
    last = None
    stable = 0
    for _ in range(16):
        await asyncio.sleep(0.08)
        if probe.interrupted:
            return None
        if await page.locator('[aria-busy="true"]').count():
            stable = 0
            last = None
            continue
        state = (await capture(page, SELECTOR)).state
        stable = stable + 1 if last == state else 1
        if stable >= 4:
            return state
        last = state
    return None


async def follow_path(
    page: Any, probe: Any, op: Exercise, check: Row, chain: list[Dependency]
) -> str | None:
    """Replay only the approved prefix, inspecting each child before its parent is undone."""
    start = await page.evaluate_handle(_FRAME, SELECTOR)
    trail: list[Row] = []
    check["trail"] = trail
    problem: str | None = None

    async def visit(action: Exercise, record: Row, depth: int) -> None:
        nonlocal problem
        prior = await page.evaluate_handle(_FRAME, SELECTOR)
        before = (await capture(page, SELECTOR)).state
        expected = chain[depth - 1].state if depth else probe.plan.guard
        if before != expected or probe.interrupted:
            problem = "prerequisite_changed"
            return
        frame: Row = dict(
            before=before, kind=action.kind, ordinal=action.ordinal, digest=action.digest
        )
        trail.append(frame)

        async def exposed() -> None:
            nonlocal problem
            if probe.interrupted:
                problem = "interaction_incomplete"
                return
            state = await settled(page, probe)
            if not state:
                problem = "unstable_prerequisite"
                return
            held: list[Row] = []
            if action.kind == "icon_menu":
                # Supplemental icons have no ordinal in the original control inventory.
                # Only record which original links became visible. Never offer them here.
                edges = []
                for index in record["actual"]["visible_links"]:
                    held.append(
                        dict(
                            ordinal=index, original=index, reason="revealed", excluded="link_effect"
                        )
                    )
            else:
                edges = await available(page, start, prior, action, state, held)
            frame["held"] = held
            if probe.interrupted or (await capture(page, SELECTOR)).state != state:
                problem = "unstable_prerequisite"
                return
            frame.update(active=state, available=[edge.model_dump() for edge in edges])
            record["observed"] = state
            if depth == len(chain):
                return
            next_step = chain[depth]
            if next_step not in edges:
                problem = "prerequisite_changed"
                return
            nested: Row = dict(executed=False, result="UNTESTED")
            await visit(next_step.target, nested, depth + 1)

        during = exposed if action.kind in OPENERS else None
        if action.kind in KINDS:
            issue = await gesture(page, action, record, probe, during=during)
        else:
            issue = await exercise(
                page, action, record, lambda: probe.interrupted, explore=True, during=during
            )
        restored = await settled(page, probe)
        if restored is None:
            problem = problem or "unstable_prerequisite"
        frame.update(
            after=restored or (await capture(page, SELECTOR)).state,
            result=record["result"],
            actual=record.get("actual", {}),
            expected=record.get("expected", {}),
            executed=record["executed"],
        )
        if during is None:
            frame.update(active=record.get("observed"), available=[])
        if issue or probe.interrupted or frame["before"] != frame["after"]:
            problem = issue or "path_not_restored"
        await prior.dispose()

    await visit(op, check, 0)
    await start.dispose()
    if problem:
        check["result"] = "UNTESTED"
    elif any(frame["result"] == "FAIL" for frame in trail):
        check["result"] = "FAIL"
    elif len(trail) != len(chain) + 1 or any(f["result"] != "PASS" for f in trail):
        check["result"] = "UNTESTED"
        problem = "incomplete_path"
    return problem


def complete_cases(kind: str, check: Row) -> bool:
    if kind not in ("pattern", "stepped"):
        return True
    cases = check.get("expected", {}).get("cases")
    if not isinstance(cases, list) or not 2 <= len(cases) <= 6:
        return False
    if kind == "pattern":
        if len(cases) > 5 or cases != ["format", *(f"group{i}" for i in range(1, len(cases)))]:
            return False
    else:
        if (
            cases[:2] != ["under", "min"]
            or cases[-1] != "over"
            or cases[-2] not in ("off_grid", "off_grid_max")
        ):
            return False
        if cases[2:-2] not in ([], ["last"], ["middle", "last"]):
            return False
    actual = check.get("actual", {})
    return (
        actual.get("restored") is True
        and actual.get("completed") == 1
        and all(actual.get(f"case_{case}") is True for case in cases)
    )


def verify_path(op: Exercise, chain: list[Dependency], check: Row) -> None:
    """Check every edge against the frozen chain and the enclosing restored state."""
    trail = check.get("trail")
    if not isinstance(trail, list) or len(trail) != len(chain) + 1:
        raise ValueError("Incomplete prerequisite observations")
    for index, action in enumerate([op, *(e.target for e in chain)]):
        frame = trail[index]
        effects = frame["actual"]
        expected = chain[index - 1].state if index else check["before"]
        edges = [Dependency.model_validate(item) for item in frame["available"]]
        if action.kind == "icon_menu" and (
            edges
            or chain
            or frame["active"] == frame["before"]
            or effects != check.get("actual")
            or frame.get("held")
            != [
                dict(ordinal=i, original=i, reason="revealed", excluded="link_effect")
                for i in effects.get("visible_links", [])
            ]
        ):
            raise ValueError("Unverified menu effects")
        if (
            frame["executed"] is not True
            or frame["result"] != "PASS"
            or (frame["kind"], frame["ordinal"], frame["digest"])
            != (action.kind, action.ordinal, action.digest)
            or frame["before"] != expected
            or frame["after"] != expected
            or not frame["active"]
            or (index == 0 and frame["active"] != check["observed"])
            or len(edges) > 30
            or any(
                e.state != frame["active"]
                or e.target.kind not in TARGETS
                or e.target.path != op.path
                for e in edges
            )
            or (index < len(chain) and chain[index] not in edges)
            or effects.get("completed") != 1
            or effects.get("restored") is not True
            or not all(effects.values())
            or not complete_cases(action.kind, frame)
            or (action.kind in KINDS and not confirmed_effect(frame, None, [], action))
        ):
            raise ValueError("Inconsistent prerequisite evidence")
