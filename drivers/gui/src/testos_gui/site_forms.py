"""Inspect native forms on offline pages. Never expose the transport fields."""

import hashlib
import re

from testos_contracts.browser_case import TextForm

from .browser_case import CONTAINER, SUBMIT, OfflinePage
from .tour import AXE_SHA


def credentials(tab: OfflinePage, path: str, user: str, password: str) -> bytes:
    """One plain, self-posting login form. Do not store a trace or expose its values."""
    tab.check(path)
    page = tab.page
    form = page.locator("form")
    if form.count() != 1 or not form.evaluate("""f=>
        f.method==='post' && f.action===location.href && !f.target &&
        f.enctype==='application/x-www-form-urlencoded' &&
        [...f.elements].every(e=>f.contains(e)&&!e.disabled&&!e.hasAttribute('form'))"""):
        raise ValueError("Unsupported login form")
    button = form.locator(SUBMIT)
    if button.count() != 1 or button.evaluate("""e=>!!e.name||
        ['formaction','formtarget','formmethod','formenctype'].some(a=>e.hasAttribute(a))"""):
        raise ValueError("Unexpected login submitter")
    values = {}
    for selector, value in (
        ("input:not([type]),input[type=text i],input[type=email i]", user),
        ("input[type=password i]", password),
    ):
        control = form.locator(selector)
        if control.count() != 1 or control.input_value() or not control.is_visible():
            raise ValueError("Missing or ambiguous login field")
        name = control.get_attribute("name")
        if not name or name in values or name == tab.csrf:
            raise ValueError("Invalid login field")
        values[name] = value
        control.fill(value)
    if form.evaluate("f=>f.elements.length") != 3 + int(bool(tab.csrf)):
        raise ValueError("Unapproved login field")
    return tab.capture(
        path,
        TextForm(index=0, controls=[], submitter=button.evaluate("e=>e.localName")),
        values,
        lambda *_: button.click(),
    )


def label_findings(tab: OfflinePage, shape: TextForm, axe: bytes) -> list[str]:
    """Run the pinned label rule against a value-free copy. Map by node identity."""
    if hashlib.sha256(axe).hexdigest() != AXE_SHA:
        raise ValueError("Check the approved accessibility engine")
    markup = tab.page.evaluate("""()=>{
        const doc=document.documentElement.cloneNode(true);
        for(const el of doc.querySelectorAll('input,textarea')){
            el.removeAttribute('value');
            if(el.localName==='textarea')el.textContent='';
        }
        return doc.outerHTML;
    }""")
    ctx = tab.context.browser.new_context(offline=True, service_workers="block")
    try:
        ctx.route("**/*", lambda r: r.abort())
        page = ctx.new_page()
        page.set_content(
            "<!doctype html><meta http-equiv='Content-Security-Policy' "
            "content=\"default-src 'none'\">" + markup,
            timeout=3000,
        )
        page.evaluate(axe.decode() + "\n;void 0")
        result = page.evaluate(
            """async ([index,names])=>{
            const f=document.forms[index];
            const fields=names.map(n=>f.elements.namedItem(n));
            const r=await Promise.race([
                axe.run(f,{elementRef:true,runOnly:{type:'rule',values:['label']}}),
                new Promise((_,reject)=>setTimeout(()=>reject(Error('label timeout')),5000))
            ]);
            if(r.incomplete.length)throw Error('incomplete');
            const checked=new Set([...r.passes,...r.violations]
                .flatMap(v=>v.nodes.map(n=>n.element)));
            if(fields.some((e,i)=>!checked.has(e)||e!==f.elements.namedItem(names[i])))
                throw Error('unverified label target');
            const issues=new Set(r.violations.flatMap(v=>v.nodes.map(n=>n.element)));
            return names.filter((_,i)=>issues.has(fields[i]));
        }""",
            [shape.index, [c.name for c in shape.controls]],
        )
        return list(result)
    finally:
        ctx.close()


def linked_row(tab: OfflinePage, edit: str, detail: str, expected: list[str]) -> bool:
    if not tab.can_follow(edit) or not tab.can_follow(detail):
        return False
    return bool(
        tab.link(edit).evaluate(
            """(link,[container,detail,values])=>{
        const row=link.closest(container);
        const anchor=[...document.links].find(a=>a.getAttribute('href')===detail);
        if(!row || anchor?.closest(container)!==row)return false;
        const lines=row.innerText.split(/[\\n\\t]/).map(x=>x.trim());
        return values.every((v,i)=>lines.filter(x=>x===v).length===1 &&
            (i===0 || lines.indexOf(values[i-1])<lines.indexOf(v)));
    }""",
            [CONTAINER, detail, expected],
        )
    )


def detail_matches(tab: OfflinePage, expected: dict[str, str], removed: list[str]) -> bool:
    """Require exact visible label/value pairs. Never match a bare substring."""
    text = tab.page.locator("body").inner_text()
    if any(old in text for old in removed):
        return False

    def key(name: str) -> str:
        return re.sub(r"[\s_-]+", "", name).casefold()

    pairs = {}
    for line in text.splitlines():
        parts = re.split(r"[:：\t]", line, maxsplit=1)
        if len(parts) == 2:
            label = key(parts[0])
            if label in pairs:
                return False
            pairs[label] = parts[1].strip()
    return len({key(n) for n in expected}) == len(expected) and all(
        pairs.get(key(name)) == value for name, value in expected.items()
    )
