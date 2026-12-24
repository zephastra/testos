"""Playwright actions for public native text forms. No network, redirects, or site scripts."""

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl

from testos_contracts.browser_case import BrowserRule, TextField, TextForm
from testos_contracts.form_shape import FieldShape

from .form import CSP, ORIGIN

SUBMIT = 'input[type="submit" i],button[type="submit" i],button:not([type])'
CONTAINER = 'article,tr,li,[role="row"],[role="listitem"]'
Row = dict[str, Any]


class OfflinePage:
    def __init__(self, browser: Any, *, csrf: str | None = None):
        self.csrf = csrf
        self.context = browser.new_context(
            java_script_enabled=False, offline=True, accept_downloads=False, service_workers="block"
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(2200)
        self.pending: tuple[str, str, str] | None = None
        self.post: bytes | None = None
        self.denied = False
        self.context.route("**/*", self._capture)
        self.context.on("page", self.deny)
        self.page.on("download", self.deny)
        self.page.on("websocket", self.deny)

    def deny(self, *_: Any) -> None:
        self.denied = True

    def _capture(self, route: Any) -> None:
        req = route.request
        if not (
            self.pending
            and req.is_navigation_request()
            and req.frame == self.page.main_frame
            and req.method == self.pending[0]
            and req.url == ORIGIN + self.pending[1]
        ):
            self.denied = True
            route.abort()
            return
        method, _, body = self.pending
        self.pending = None
        if method == "POST":
            if req.headers.get("content-type") != "application/x-www-form-urlencoded":
                self.denied = True
            self.post = req.post_data_buffer or b""
        route.fulfill(
            status=200,
            headers={"Content-Security-Policy": CSP, "Content-Type": "text/html; charset=utf-8"},
            body=body,
        )

    def check(self, path: str) -> None:
        if (
            self.pending
            or self.denied
            or self.page.url != ORIGIN + path
            or self.page.locator("base,iframe,frame,meta[http-equiv=refresh i]").count()
        ):
            raise ValueError("Unexpected browser transition")

    def link(self, path: str) -> Any:
        return self.page.locator(f'a[href="{path}"]')

    def can_follow(self, path: str) -> bool:
        link = self.link(path)
        return (
            link.count() == 1
            and link.is_visible()
            and not link.evaluate(
                "a=>a.hasAttribute('download') || !!a.target || !!a.relList.contains('external')"
            )
        )

    def load(self, path: str, html: str, *, follow: bool = False) -> None:
        self.pending = ("GET", path, html)
        if follow:
            if not self.can_follow(path):
                raise ValueError("Missing or ambiguous public link")
            self.link(path).click()
        else:
            self.page.goto(ORIGIN + path)
        self.check(path)

    def inspect(self, path: str, action: str, prior: dict[str, str]) -> TextForm:
        self.check(path)
        forms = self.page.locator("form")
        if forms.count() > 16:
            raise ValueError("Too many forms")
        matches = [
            i
            for i, f in enumerate(forms.all())
            if (f.get_attribute("action") or path) == action
            and (f.get_attribute("method") or "").lower() == "post"
        ]
        if len(matches) != 1:
            raise ValueError("Ambiguous form")
        form = forms.nth(matches[0])
        if not form.is_visible() or not form.evaluate("""f =>
            f.enctype==='application/x-www-form-urlencoded' && !f.target &&
            !f.noValidate && !f.hasAttribute("onsubmit") &&
            f.elements.length<=8 && Array.from(f.elements).every(e=>f.contains(e))"""):
            raise ValueError("Unsupported form")
        button = form.locator(SUBMIT)
        if (
            button.count() != 1
            or not button.is_visible()
            or not button.is_enabled()
            or button.evaluate("""e=>['name','formaction','formtarget','formmethod','formenctype',
                    'formnovalidate','form'].some(a=>e.hasAttribute(a))""")
        ):
            raise ValueError("Expected one plain submitter")
        controls = []
        fields = form.locator("input:not([type=submit i]),textarea")
        if fields.count() + 1 != form.evaluate("f=>f.elements.length"):
            raise ValueError("Unregistered control")
        if self.csrf:
            self.token(form)
        for el in fields.all():
            if self.csrf and el.get_attribute("name") == self.csrf:
                continue
            if not el.is_visible() or not el.is_editable():
                raise ValueError("Expected public editable fields")
            data = el.evaluate("""e=>({name:e.name,tag:e.localName,kind:e.type,
                required:e.required,low:e.minLength,high:e.maxLength,
                restricted:['form','pattern','list','dirname','readonly','inputmode','autocomplete']
                .some(a=>e.hasAttribute(a))})""")
            if (
                data["restricted"]
                or data["kind"] not in ("text", "textarea")
                or el.input_value() != prior.get(data["name"], "")
            ):
                raise ValueError("Unexpected field or value")
            controls.append(
                TextField(
                    name=data["name"],
                    tag=data["tag"],
                    shape=FieldShape(
                        kind="text",
                        required=data["required"],
                        low=max(0, data["low"]),
                        high=data["high"] if data["high"] >= 0 else None,
                    ),
                )
            )
        return TextForm(
            index=matches[0], controls=controls, submitter=button.evaluate("e=>e.localName")
        )

    def observe_text(
        self, path: str, captions: list[str]
    ) -> tuple[TextForm, dict[str, str], dict[str, str]]:
        """Inspect only the self-posting form. Values remain local for independent matching."""
        self.check(path)
        fields = self.page.evaluate("""() => {
            const forms = [...document.forms].filter(f =>
                f.method === 'post' && (!f.getAttribute('action') ||
                f.getAttribute('action') === location.pathname));
            if (forms.length !== 1 || forms[0].elements.length > 8) return [];
            return [...forms[0].elements].filter(e => e.type === 'text' || e.type === 'textarea')
                .map(e => [e.name, e.value]);
        }""")
        prior = dict(fields)
        if not prior or len(prior) != len(fields) or any(len(x) > 2048 for x in prior.values()):
            raise ValueError("Expected uniquely named short text controls")
        shape = self.inspect(path, path, prior)
        if sorted(prior) != sorted(c.name for c in shape.controls):
            raise ValueError("Control set changed")
        form = self.page.locator("form").nth(shape.index)
        labels = {}
        for control in shape.controls:
            el = form.locator(f'{control.tag}[name="{control.name}"]')
            # Adjacent text is a hint, never evidence of an accessible name.
            label = el.evaluate("""e => {
                const row = e.closest('tr');
                const cell = row?.cells[0];
                const fallback = cell && !cell.contains(e) ? cell.innerText : '';
                return (e.labels.length === 1 ? e.labels[0].innerText :
                    e.getAttribute('aria-label') || fallback).trim();
            }""")
            if label in captions:
                labels[control.name] = label
        return shape, prior, labels

    def token(self, form: Any) -> str:
        field = form.locator("input[type=hidden i]")
        if (
            not self.csrf
            or field.count() != 1
            or form.locator(f'[name="{self.csrf}"]').count() != 1
            or field.get_attribute("name") != self.csrf
            or not field.is_enabled()
            or not 1 <= len(field.input_value()) <= 256
        ):
            raise ValueError("Missing or ambiguous anti-forgery field")
        return str(field.input_value())

    def capture(
        self,
        action: str,
        form: TextForm,
        values: dict[str, str],
        perform: Callable[[Any, TextForm, dict[str, str]], None],
    ) -> bytes:
        self.post = None
        expected = dict(values)
        if self.csrf:
            target = self.page.locator("form").nth(form.index)
            expected[self.csrf] = self.token(target)
        self.pending = ("POST", action, "<!DOCTYPE html><title>Captured</title>")
        perform(self.page, form, values)
        self.check(action)
        if self.post is None or len(self.post) > 2048:
            raise ValueError("No bounded native request")
        data = parse_qsl(
            self.post.decode("ascii"),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=7 if self.csrf else 6,
            errors="strict",
        )
        if len(data) != len(expected) or dict(data) != expected:
            raise ValueError("Native request differs from the approved fields")
        return self.post

    def ordered(
        self, action: str, shape: TextForm, values: dict[str, str], order: list[str]
    ) -> tuple[bytes, list[str]]:
        names = [c.name for c in shape.controls]
        if sorted(names) != sorted(order):
            raise ValueError("Missing or repeated control")
        filled: list[str] = []

        def decide(pending: list[str], checked: list[str]) -> list[str]:
            if pending:
                return ["f" + str(names.index(k) + 1) for k in order]
            filled.extend(names[int(code[1:]) - 1] for code in checked)
            if filled != order:
                raise ValueError("Unexpected fill order")
            return []

        body = self.capture(action, shape, values, lambda p, f, v: interactive(p, f, v, decide))
        return body, filled

    def verify(self, path: str, values: dict[str, str], removed: list[str]) -> bool:
        # Require the link and every value in the same visible record, never global flash text.
        if any(x in self.page.locator("body").inner_text() for x in removed):
            return False
        if not values:
            return bool(self.link(path).count() == 0)
        if not self.can_follow(path):
            return False
        return bool(
            self.link(path).evaluate(
                """(link,args)=>{
            const row=link.closest(args[0]);
            if (!row) return false;
            const lines=row.innerText.split(/[\\n\\t]/).map(s=>s.trim());
            return args[1].every(v=>lines.filter(s=>s===v).length===1);
        }""",
                [CONTAINER, list(values.values())],
            )
        )


def actions(form: TextForm, values: dict[str, str]) -> list[tuple[str, str]]:
    return [(f'{c.tag}[name="{c.name}"]', values[c.name]) for c in form.controls]


def perform(page: Any, form: TextForm, values: dict[str, str]) -> None:
    """The same bounded Playwright actions are used on each authorized replay."""
    target = page.locator("form").nth(form.index)
    for selector, value in actions(form, values):
        target.locator(selector).fill(value)
    target.locator(SUBMIT).click()


def interactive(
    page: Any,
    form: TextForm,
    values: dict[str, str],
    decide: Callable[[list[str], list[str]], list[str]],
) -> None:
    """A client can choose field order or stop. Only reviewed samples reach the page."""
    target = page.locator("form").nth(form.index)
    fields = {f"f{i + 1}": pair for i, pair in enumerate(actions(form, values))}
    pending = list(fields)
    checked: list[str] = []
    while pending:
        ids = decide(pending.copy(), checked.copy())
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= set(pending):
            raise ValueError("Invalid fill selection")
        for key in ids:
            selector, value = fields[key]
            el = target.locator(selector)
            el.fill(value)
            if el.input_value() != value or not el.evaluate("e=>e.validity.valid"):
                raise ValueError("Cannot confirm the field")
            pending.remove(key)
            checked.append(key)
    if not target.evaluate("f=>f.checkValidity()") or any(
        target.locator(selector).input_value() != value for selector, value in fields.values()
    ):
        raise ValueError("Form changed before submission")
    if decide([], checked):
        raise ValueError("Expected a submit decision")
    target.locator(SUBMIT).click()


def render(
    rule: BrowserRule, forms: dict[str, TextForm], order: dict[str, list[str]] | None = None
) -> str:
    """Generate readable Playwright source. The runner never imports an artifact."""
    lines = [
        '"""Playwright submit steps. Only for the guarded offline TestOS runner."""',
        "def submit(page, operation):",
        "    if not page.url.startswith('http://testos.invalid/'):",
        "        raise ValueError('Expected the offline browser')",
    ]
    for op in rule.operations():
        form = forms[op]
        values = form.values(rule, op)
        lines.extend(
            [
                f"    if operation == {op!r}:",
                f"        form = page.locator('form').nth({form.index})",
            ]
        )
        steps = actions(form, values)
        if order is not None:
            names = [c.name for c in form.controls]
            steps = [steps[names.index(n)] for n in order[op]]
        for selector, value in steps:
            lines.append(f"        form.locator({selector!r}).fill({value!r})")
        lines.append(f"        return form.locator({SUBMIT!r}).click()")
    return "\n".join([*lines, "    raise ValueError('Unexpected operation')", ""])
