"""Opt-in, browser-local operations. No caller-provided script, selector or form value."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator
from testos_contracts.ui_state import (
    FieldTrial,
    SelectEffect,
    ToggleObservation,
    command_matches,
    field_sample,
)

from .observations import Watch, compare, read_result
from .surface import EXPOSED, EXTENDED, SPECIAL, capture, interact


class Exercise(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    path: str
    test_id: str
    kind: Literal[
        "text",
        "textarea",
        "search",
        "email",
        "checkbox",
        "radio",
        "date",
        "time",
        "select",
        "button",
        "tab",
        "number",
        "range",
        "hover",
        "scroll",
        "upload",
        "link",
        "fragment",
        "panel",
        "dialog_open",
        "pressed",
        "nav_toggle",
        "icon_menu",
        "multi",
        "cycle",
        "length",
        "stepped",
        "pattern",
    ]
    ordinal: int = Field(ge=0, le=499)
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    repeat: int = Field(default=1, ge=1, le=5)
    expect: Literal["restore", "change", "disabled", "command"]
    cents: int | None = Field(default=None, ge=1, le=999999999)

    @model_validator(mode="after")
    def validate_action(self) -> Self:
        if self.test_id != f"{self.kind}-{self.ordinal}":
            raise ValueError("Inconsistent control identity")
        if self.expect == "command":
            if not isinstance(self, CommandExercise) or self.repeat != 1 or self.cents is not None:
                raise ValueError("A single command needs an approved field effect")
        elif self.kind == "button":
            if self.expect == "restore":
                raise ValueError("Confirm the button outcome")
        elif self.expect != "restore" or self.repeat != 1 or self.cents is not None:
            raise ValueError("Fields require one round trip")
        return self


class CommandExercise(Exercise):
    """A reviewed command must create one specific new input in the same form."""

    effect: SelectEffect

    @model_validator(mode="after")
    def command_only(self) -> Self:
        if self.kind != "select" or self.expect != "command":
            raise ValueError("A command requires a select and an independent effect")
        return self


# Examine names in this document only. Never interpolate a name as a selector.
COMMAND_SAMPLE = """(el, rule) => {
 if (!el.isConnected || el.closest('[data-private],[inert],[hidden],[aria-disabled=true]'))
   return null;
 const options = Array.from(el.options).filter(o => o.value === rule.option);
 const targets = Array.from(document.querySelectorAll("input,textarea,select"))
   .filter(t => t.name === rule.target);
 const t = targets[0];
 const usable = targets.length === 1 && t.form === el.form &&
   (t.localName === "input" ? t.type : t.localName) === rule.kind &&
   !t.matches(':disabled') && !t.readOnly && !t.closest(
      '[data-private],[inert],[hidden],[contenteditable],[aria-disabled=true],[aria-hidden=true]')
   && t.getClientRects().length > 0 && getComputedStyle(t).visibility === 'visible'
   && !/password|secret|token|otp|credit.card|cc-|webauthn|transaction/i.test(
      [t.id,t.name,t.autocomplete].join(" "));
 return {selected:el.selectedIndex, count:targets.length, usable,
    option:options.length === 1 && !options[0].matches(':disabled') ? options[0].index : -1};
}"""


async def command(
    page: Any,
    element: Any,
    op: CommandExercise,
    check: dict[str, Any],
    interrupted: Callable[[], bool],
) -> str | None:
    rule = op.effect.model_dump()
    check["expected"]["effect"] = rule
    actual = check["actual"]
    start = await element.evaluate(COMMAND_SAMPLE, rule)
    if (
        not start
        or start["count"] != 0
        or start["option"] < 0
        or start["selected"] == start["option"]
        or interrupted()
    ):
        return "command_precondition"
    actual["absent_before"] = True
    await element.select_option(value=op.effect.option, timeout=900)
    check["executed"] = True
    actual["completed"] = 1
    previous = None
    for _ in range(10):
        await asyncio.sleep(0.08)
        current = await element.evaluate(COMMAND_SAMPLE, rule)
        if interrupted() or not current:
            return "interaction_incomplete"
        if current == previous and current["usable"] and current["selected"] == start["selected"]:
            break
        previous = current
    check["observed"] = (await capture(page, SELECTOR)).state
    await asyncio.sleep(0.16)
    if (
        interrupted()
        or await element.evaluate(COMMAND_SAMPLE, rule) != current
        or (await capture(page, SELECTOR)).state != check["observed"]
    ):
        return "command_unstable"
    actual.update(
        reset=current["selected"] == start["selected"],
        matches=current["count"],
        usable=current["usable"],
    )
    check["result"] = "PASS" if command_matches(actual) else "FAIL"
    return None


class WatchedExercise(Exercise):
    # Preserve old plan serialization and fingerprints.
    watch: Watch

    @model_validator(mode="after")
    def check_target(self) -> Self:
        if self.kind != "button" or self.cents is not None:
            raise ValueError("Select one result for a button")
        return self


SELECTOR = "a[href],button,input:not([type=hidden]),textarea,select,summary,[role=tab]"
# Bind the control and its local context, excluding mutable cart state and enabledness.
IDENTIFY = r"""async (el,i,hints=false)=>{
 if(!(__exposed__)(el))return null;
 const kind=el.localName==='input'?el.type:el.localName;
 if(!['text','search','email','textarea','select','checkbox','button'].includes(kind)
    ||el.localName==='input' && kind==='button'
    ||el.closest('a,[inert],[hidden],[data-private],[aria-hidden=true],[contenteditable]')
    ||!el.getClientRects().length||getComputedStyle(el).visibility!=='visible'
    ||el.hasAttribute('formaction')||el.hasAttribute('popovertarget')
    ||el.hasAttribute('commandfor')) return null;
 if(kind==='button'){
   if(el.form||el.closest('form')||el.hasAttribute('form')||el.hasAttribute('aria-expanded')
      ||el.hasAttribute('aria-controls')||el.type==='reset') return null;
 }else{
   if(el.matches(':disabled')||el.readOnly||el.getAttribute('aria-disabled')==='true'
      ||/password|one-time-code|cc-|webauthn|transaction/i.test(el.autocomplete)
      ||/password|token|secret|otp|credit.card/i.test([el.id,el.name].join(' ')))return null;
   if(kind==='select'){
     if(el.multiple||el.selectedIndex<0||el.options.length>100||
        !Array.from(el.options).some(o=>!o.selected&&!o.matches(':disabled')))return null;
   }else if(kind!=='checkbox' && (el.value!==''||el.pattern||el.minLength>6||
            el.maxLength>=0&&el.maxLength<(kind==='email'?20:6)))return null;
 }
 const key=JSON.stringify([i,kind,el.id,el.name,el.type,el.dataset.testid,el.required,
    el.getAttribute('aria-label')?.slice(0,200),el.textContent.slice(0,256),
    el.labels?.[0]?.textContent.slice(0,128),el.parentElement.id,
    el.closest('li')?.textContent.slice(0,200),el.form?.id,
    kind==='checkbox'?el.checked:kind==='select'?el.selectedIndex:null]);
 let label=null;
 if(hints===true){
   const source=kind==='button'?el:el.labels?.[0];
   if(!el.querySelector('[data-private],[hidden],[aria-hidden=true],input,textarea,select')){
     label=el.getAttribute('aria-label');
     if(!label && source && !source.children.length && source.getClientRects().length &&
        !source.closest('[data-private],[hidden],[aria-hidden=true],[inert],[contenteditable]') &&
        getComputedStyle(source).visibility==='visible')label=source.textContent;
   }
   label=label && label.length<=128 ? label.replace(/\s+/g,' ').trim() : null;
   if(!label || !/^[a-zA-Z\u4e00-\u9fff ]{1,24}$/.test(label))label=null;
 }
 const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(key));
 const hex=Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('');
 const result=[i,kind,hex];
 return hints===true?[...result,label]:result;
}""".replace("__exposed__", EXPOSED)
OFFER = f"""async ()=>Promise.all(Array.from(document.querySelectorAll('{SELECTOR}'))
 .slice(0,500).map({IDENTIFY}))"""
LABEL_OFFER = f"""async ()=>Promise.all(Array.from(document.querySelectorAll('{SELECTOR}'))
 .slice(0,500).map((el,i)=>({IDENTIFY})(el,i,true)))"""


def short_label(value: Any) -> bool:
    """Restrict label shape. A human must still review each label for privacy."""
    return (
        isinstance(value, str)
        and value == " ".join(value.split())
        and bool(re.fullmatch(r"[A-Za-z\u4e00-\u9fff ]{1,24}", value))
        and not re.search(
            r"password|passcode|secret|token|api key|otp|密码|密钥|验证码|口令", value, re.I
        )
    )


# Only a transient hash and matched flags cross the browser boundary.
SNAPSHOT = rf"""async cents=>{{
 const text=document.body.innerText;
 const controls=Array.from(document.querySelectorAll('{SELECTOR}')).slice(0,500)
   .map(e=>[e.localName,e.type,e.disabled,e.checked,e.selectedIndex,!!e.value,
      e.getAttribute('aria-expanded'),e.getAttribute('aria-pressed')]);
 const bytes=new TextEncoder().encode(JSON.stringify([text,controls]));
 const hash=await crypto.subtle.digest('SHA-256',bytes);
 const amount=cents!==null && Array.from(text.matchAll(
    /[$¥￥]\s*((?:\d{{1,3}}(?:,\d{{3}})+|\d+)\.\d{{2}})(?!\d)/g))
    .some(m=>Number(m[1].replace(/[,.]/g,''))===cents);
 return [Array.from(new Uint8Array(hash)).join('.'),amount];
}}"""


async def discover(
    page: Any, path: str, hints: dict[str, str] | None = None, *, explore: bool = False
) -> list[Exercise]:
    result: list[Exercise] = []
    items = await page.evaluate(LABEL_OFFER if hints is not None else OFFER)
    if explore:
        special = await page.evaluate(
            f"""async ()=>Promise.all(Array.from(document.querySelectorAll('{SELECTOR}'))
             .slice(0,500).map(async (e,i)=>
                (await ({SPECIAL})(e,i)) || (e.matches('[role=tab]')?false:null)))"""
        )
        items = [old if new is None else new for new, old in zip(special, items, strict=True)]
    for item in items:
        if item:
            ordinal, kind, digest = item[:3]
            if hints is not None and len(result) < 30 and len(item) > 3 and short_label(item[3]):
                hints[path + ":" + digest] = item[3]
            result.append(
                Exercise(
                    path=path,
                    ordinal=ordinal,
                    kind=kind,
                    digest=digest,
                    test_id=f"{kind}-{ordinal}",
                    expect="change" if kind == "button" else "restore",
                )
            )
    return result


async def exercise(
    page: Any,
    op: Exercise,
    check: dict[str, Any],
    interrupted: Callable[[], bool],
    *,
    explore: bool = False,
    field_trial: FieldTrial | None = None,
    during: Callable[[], Awaitable[None]] | None = None,
) -> str | None:
    actual: dict[str, Any] = {"completed": 0}
    check.update(
        expected={"repeat": op.repeat, "state": op.expect, "cents": op.cents}, actual=actual
    )
    watch = op.watch if isinstance(op, WatchedExercise) else None
    initial_result = None
    if watch:
        check["expected"]["watch"] = watch.model_dump(exclude={"digest"})
        initial_result = await read_result(page, watch)
        if initial_result is None:
            return "result_unavailable"
    for i in range(op.repeat):
        if interrupted():
            return "interaction_incomplete"
        element = await page.locator(SELECTOR).nth(op.ordinal).element_handle(timeout=650)
        if not element or await element.evaluate(
            SPECIAL if op.kind in EXTENDED else IDENTIFY, op.ordinal
        ) != [
            op.ordinal,
            op.kind,
            op.digest,
        ]:
            return "control_changed"
        if not await element.is_enabled():
            if not i:
                return "precondition"
            actual["disabled"] = True
            check["result"] = "FAIL"
            return None
        if isinstance(op, CommandExercise):
            return await command(page, element, op, check, interrupted)
        if op.kind in EXTENDED:
            return await interact(page, element, op.kind, check, interrupted, SELECTOR, during)
        if op.kind == "button":
            before, present = await page.evaluate(SNAPSHOT, op.cents)
            if not i and present:
                return "amount_already_visible"
            await element.click(timeout=1000)
            check["executed"] = True
            actual["completed"] += 1
            last = i + 1 == op.repeat
            for _ in range(16):
                await asyncio.sleep(0.05)
                if interrupted():
                    return "interaction_incomplete"
                after, amount = await page.evaluate(SNAPSHOT, op.cents)
                actual["changed"] = before != after
                actual["disabled"] = not await element.is_enabled()
                if op.cents is not None:
                    actual["amount_visible"] = amount
                seen = await read_result(page, watch) if watch else None
                if watch and last:
                    actual["matched"] = compare(watch, initial_result, seen)
                if (actual["changed"] or watch and seen != initial_result) and (
                    not last
                    or (
                        (op.expect == "change" or actual["disabled"])
                        and (op.cents is None or amount)
                        and (not watch or actual["matched"] is True)
                    )
                ):
                    # Require a settled observation, not a transient loading/disabled flag.
                    await asyncio.sleep(0.15)
                    stable, still_visible = await page.evaluate(SNAPSHOT, op.cents)
                    if (
                        stable == after
                        and amount == still_visible
                        and (not watch or await read_result(page, watch) == seen)
                    ):
                        actual["changed"] = True
                        break
            else:
                if watch and last and actual.get("matched") is None:
                    return "result_unavailable"
                check["result"] = "FAIL"
                return None
        else:
            if op.kind == "checkbox":
                initial = await element.is_checked()
                await element.click(timeout=900)
                check["executed"] = True
                observed = await element.is_checked()
                if explore:
                    check["observed"] = (await capture(page, SELECTOR)).state
                if during and observed != initial:
                    await during()
                    if interrupted():
                        return "interaction_incomplete"
                await element.set_checked(initial, timeout=900)
                toggle = ToggleObservation(
                    before=initial, observed=observed, after=await element.is_checked()
                )
                actual.update(toggle.checks())
                if toggle.outcome() != "PASS":
                    actual["completed"] += 1
                    check["result"] = toggle.outcome()
                    return None if actual["restored"] else "restore_failed"
            elif op.kind == "select":
                index, other = await element.evaluate("""e=>[e.selectedIndex,
                    Array.from(e.options).find(o=>!o.selected&&!o.matches(':disabled')).index]""")
                if explore:
                    before_count = await page.locator(SELECTOR).count()
                await element.select_option(index=other, timeout=900)
                check["executed"] = True
                actual["changed"] = await element.evaluate("e=>e.selectedIndex") == other
                if explore:
                    check["observed"] = (await capture(page, SELECTOR)).state
                if during and actual["changed"]:
                    await during()
                    if interrupted():
                        return "interaction_incomplete"
                if explore and not actual["changed"]:
                    check["control_delta"] = await page.locator(SELECTOR).count() - before_count
                if await element.evaluate("e=>e.selectedIndex") != index:
                    await element.select_option(index=index, timeout=900)
                actual["restored"] = await element.evaluate("e=>e.selectedIndex") == index
            else:
                value = "testos@example.test" if op.kind == "email" else "testos"
                if field_trial and field_trial.recipe:
                    value = field_sample(field_trial.recipe, field_trial.hint)
                    check["expected"]["recipe"] = field_trial.recipe
                validity = "e=>[e.required,e.validity.valueMissing,e.validity.valid]"
                start = await element.evaluate(validity)
                await element.fill(value, timeout=900)
                check["executed"] = True
                actual["changed"] = await element.input_value() == value
                actual["valid"] = (await element.evaluate(validity))[2] is True
                if start[0]:
                    actual["required_empty"] = start[1] is True
                if explore:
                    check["observed"] = (await capture(page, SELECTOR)).state
                await element.fill("", timeout=900)
                actual["restored"] = (
                    await element.input_value() == "" and await element.evaluate(validity) == start
                )
            actual["completed"] += 1
            if not all(actual.values()):
                check["result"] = "FAIL"
                return None if actual["restored"] else "restore_failed"
    check["result"] = "PASS"
    return None
