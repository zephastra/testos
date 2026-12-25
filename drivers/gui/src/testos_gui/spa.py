"""Bounded live JavaScript page with one exact JSON mutation, no arbitrary browser tools."""

import re
from typing import Any
from urllib.parse import urlsplit

from testos_contracts.spa import Selection, SpaEdit, SpaIntake

Row = dict[str, Any]
TEXT = 'input[type="text"]:visible, input:not([type]):visible, textarea:visible'
BUTTON = 'button:visible, [role="button"]:visible'


def fields(page: Any, plan: SpaEdit | SpaIntake) -> tuple[list[Row], dict[str, str]]:
    controls = page.locator(TEXT)
    controls.nth(len(plan.before) - 1).wait_for(timeout=15000)
    rows = controls.evaluate_all("""nodes=>nodes.map(n=>{
        let owner=n.parentElement;
        while(owner && !owner.innerText?.trim())owner=owner.parentElement;
        const text=n.labels?.[0]?.innerText || n.getAttribute("aria-label") ||
            owner?.innerText || n.placeholder || "";
        return [n.value,n.tagName,text.split("\\n")[0].trim(),n.disabled||n.readOnly]
    })""")
    if len(rows) > 16:
        raise ValueError("Review page")
    labels = []
    values = {}
    for i, (value, tag, label, locked) in enumerate(rows):
        if locked or label not in plan.labels:
            continue
        code = f"f{i}"
        labels.append(dict(id=code, tag=tag, label=label))
        values[code] = value
    return labels, values


def hover(page: Any, button: Any, allowed: list[str]) -> str:
    from playwright.sync_api import TimeoutError as WaitExpired

    # Inspect the actual hover hint when an icon button lacks accessible text.
    text = button.evaluate("b=>b.getAttribute('aria-label')||b.title||b.innerText.trim()")
    if text in allowed:
        return str(text)
    page.mouse.move(0, 0)
    page.wait_for_timeout(240)
    initial = {t.strip() for t in page.locator("body").inner_text().splitlines()}
    try:
        # Let Playwright check stability and hit testing even during SPA transitions.
        button.hover(timeout=2000)
        hint = page.wait_for_function(
            r"""args=>{
              const hints=new Set(document.body.innerText.split('\n')
                .map(t=>t.trim()).filter(t=>args.includes(t)));
              return hints.size===1 && [...hints][0];
            }""",
            arg=[n for n in allowed if n not in initial],
            timeout=1800,
        )
        return str(hint.json_value())
    except WaitExpired:
        return ""


def discover(page: Any, plan: SpaEdit | SpaIntake) -> Row:
    page.wait_for_load_state("networkidle", timeout=7000)
    labels, values = fields(page, plan)
    by_value = {v: k for k, v in plan.before.items()}
    matched = {by_value[v]: code for code, v in values.items() if v in by_value}
    if set(matched) != set(plan.before) or len(values) != len(matched):
        raise ValueError("Need unique public reference values")
    buttons = page.locator(BUTTON)
    if buttons.count() > 24:
        raise ValueError("Too many buttons")
    for _ in range(2):
        actions = {}
        for i, button in enumerate(buttons.all()):
            hint = hover(page, button, plan.labels)
            if hint:
                actions[f"b{i}"] = hint
        if isinstance(plan, SpaIntake) or plan.submit in actions.values():
            break
        if fields(page, plan) != (labels, values) or buttons.count() > 24:
            raise ValueError("Changed controls during discovery")
    if not actions or (
        isinstance(plan, SpaEdit) and list(actions.values()).count(plan.submit) != 1
    ):
        raise ValueError("Need one independently identifiable submit action")
    return dict(
        offer=dict(fields=labels, buttons=actions, change=sorted(plan.changes)), proof=matched
    )


def read_fields(page: Any, plan: SpaEdit, observation: Row) -> dict[str, str]:
    labels, values = fields(page, plan)
    if labels != observation["offer"]["fields"]:
        raise ValueError("Review changed controls")
    return {key: values[code] for key, code in observation["proof"].items()}


def edit(
    page: Any,
    plan: SpaEdit,
    observation: Row,
    choice: Selection,
    arm: Any,
    *,
    intercepted: bool = False,
) -> None:
    from playwright.sync_api import expect

    choice.validate_against(plan, observation["proof"], observation["offer"]["buttons"])
    expected = plan.before.copy()
    if read_fields(page, plan, observation) != expected:
        raise ValueError("Changed baseline")
    for name, code in choice.fields.items():
        if not re.fullmatch(r"f[0-9]{1,2}", code):
            raise ValueError("Invalid field")
        page.locator(TEXT).nth(int(code[1:])).fill(plan.changes[name])
        expected[name] = plan.changes[name]
        if read_fields(page, plan, observation) != expected:
            raise ValueError("Unexpected edit")
    button = page.locator(BUTTON).nth(int(choice.submit[1:]))
    expect(button).to_be_enabled(timeout=3500)
    # A reactive form may remount the action after validation. Re-observe only a
    # missing hint, never a mismatched one. No request is armed during this wait.
    hint = hover(page, button, plan.labels) or hover(page, button, plan.labels)
    if (
        hint != plan.submit
        or not button.is_enabled()
        or read_fields(page, plan, observation) != expected
    ):
        raise ValueError("Changed submit action")
    arm()
    if intercepted:
        # The rehearsal boundary never arms a real write. Wait for a request, not success.
        with page.expect_request(
            lambda req: req.method in ("PUT", "PATCH") and urlsplit(req.url).path == plan.endpoint,
            timeout=12000,
        ):
            button.click(timeout=3500)
        return
    with page.expect_response(
        lambda res: res.request.method == plan.method and urlsplit(res.url).path == plan.endpoint,
        timeout=12000,
    ):
        button.click(timeout=3500)
