"""Inspect a native form without evaluating site scripts or recording values."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from testos_contracts.form_shape import FieldShape, FormShape

from .form import CSP, ORIGIN


@contextmanager
def document(browser: Any, html: str) -> Iterator[Any]:
    context = browser.new_context(
        java_script_enabled=False, service_workers="block", accept_downloads=False
    )
    try:
        page = context.new_page()
        page.set_default_timeout(2000)

        def serve(route: Any) -> None:
            if route.request.url == ORIGIN + "/" and route.request.is_navigation_request():
                route.fulfill(
                    body=html,
                    content_type="text/html; charset=utf-8",
                    headers={"Content-Security-Policy": CSP},
                )
            else:
                route.abort()

        page.route("**/*", serve)
        page.goto(ORIGIN + "/", wait_until="load")
        if (
            page.url != ORIGIN + "/"
            or page.locator("base,iframe,frame,meta[http-equiv=refresh i]").count()
        ):
            raise ValueError("Unexpected navigation")
        yield page
    finally:
        context.close()


def unique(node: Any) -> Any:
    if node.count() != 1 or not node.is_visible():
        raise ValueError("Need a unique visible control")
    return node


def output(page: Any) -> str:
    return str(unique(page.locator("output[data-testid]")).get_attribute("data-testid") or "")


def integer(raw: str | None) -> int | None:
    if raw is None:
        return None
    if not re.fullmatch(r"-?(0|[1-9][0-9]{0,9})", raw):
        raise ValueError("Expected public integer constraint")
    return int(raw)


def inspect_form(page: Any) -> FormShape:
    form = unique(page.locator("form"))
    if (form.get_attribute("method") or "").lower() != "post" or page.locator("[form]").count():
        raise ValueError("Only native POST forms")
    if any(form.get_attribute(k) is not None for k in ("target", "novalidate")) or (
        form.get_attribute("enctype") not in (None, "application/x-www-form-urlencoded")
    ):
        raise ValueError("Unsupported submission")
    buttons = 'button[type="submit"],input[type="submit"]'
    button = unique(form.locator(buttons))
    if not button.is_enabled() or any(
        button.get_attribute(k) is not None
        for k in ("name", "formaction", "formmethod", "formtarget", "formenctype", "formnovalidate")
    ):
        raise ValueError("Unsupported button")
    inputs = form.locator("input,textarea,select,button")
    if not 2 <= inputs.count() <= 9:
        raise ValueError("Unsupported controls")
    fields: dict[str, FieldShape] = {}
    for e in inputs.all():
        raw: dict[str, Any] = e.evaluate("""e=>({
            type:e.type, name:e.name, tag:e.localName, required:e.required,
            unsafe:e.readOnly||e.hasAttribute('pattern')||e.multiple||e.hasAttribute('list'),
            filled:e.localName!=='select' && e.value!=='',
            min:e.getAttribute('min'),max:e.getAttribute('max'),step:e.getAttribute('step'),
            options:e.localName==='select' && e.options.length<=64 ?
                [...e.options].filter(o=>!o.matches(':disabled')).map(o=>o.value) : [],
            low:e.getAttribute('minlength'),high:e.getAttribute('maxlength')
        })""")
        if raw["type"] == "submit":
            continue
        name = raw["name"]
        if not name or name in fields or not e.is_enabled() or not e.is_visible() or raw["unsafe"]:
            raise ValueError("Unusable or ambiguous input")
        required = bool(raw["required"])
        if raw["tag"] == "select":
            values = [integer(v) for v in raw["options"] if v != ""]
            fields[name] = FieldShape.model_validate(
                dict(kind="select", required=required, options=values)
            )
        elif raw["filled"]:
            raise ValueError("Pre-filled data unsupported")
        elif raw["type"] == "number":
            fields[name] = FieldShape.model_validate(
                dict(
                    kind="number",
                    required=required,
                    low=integer(raw["min"]),
                    high=integer(raw["max"]),
                    step=1 if raw["step"] is None else integer(raw["step"]),
                )
            )
        elif raw["type"] in ("text", "email", "textarea"):
            fields[name] = FieldShape(
                kind="email" if raw["type"] == "email" else "text",
                required=required,
                low=integer(raw["low"]),
                high=integer(raw["high"]),
            )
        else:
            raise ValueError("Unsupported input")
    if len(fields) + 1 != inputs.count():
        raise ValueError("Unexpected controls")
    return FormShape(
        form_id=form.get_attribute("id") or "",
        submit=form.get_attribute("action") or "",
        fields=fields,
        output_id=output(page),
    )
