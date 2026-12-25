"""Inspect native forms on offline pages. Never expose the transport fields."""

import hashlib
import re
from typing import Any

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


def sample_listing(tab: OfflinePage, edit: str, detail: str, sample: dict[str, str]) -> list[str]:
    """Infer only complete lines in the one row that owns both approved links."""
    if not linked_row(tab, edit, detail, []):
        return []
    lines = tab.link(edit).evaluate(
        r"(a,s)=>a.closest(s).innerText.split(/[\n\t]/).map(x=>x.trim())", CONTAINER
    )
    by_value = {value: key for key, value in sample.items()}
    listing = [by_value[line] for line in lines if line in by_value]
    if len(by_value) != len(sample) or len(listing) != len(set(listing)):
        return []
    return listing


def _blocks(tab: OfflinePage) -> list[list[str]]:
    # Only visible, single text blocks. Parent/child matches must never provide two proofs.
    blocks: list[list[str]] = tab.page.locator("body").evaluate(
        """body=>{
            const selector='h1,h2,h3,h4,h5,h6,p,dd,td,li';
            const nodes=body.querySelectorAll(selector);
            if(nodes.length>256)return [];
            return [...nodes].filter(n=>!n.querySelector(selector) &&
                n.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
                n.offsetWidth && n.offsetHeight).map(n=>[n.localName,n.innerText.trim()]);
        }"""
    )
    return blocks


def sample_layout(tab: OfflinePage, sample: dict[str, str]) -> dict[str, Any]:
    """Freeze structure and column positions only. Never persist the sample text."""
    blocks = _blocks(tab)
    values = [value for _, value in blocks]
    if (
        not sample
        or len(set(sample.values())) != len(sample)
        or any(not v or values.count(v) != 1 for v in sample.values())
    ):
        return {}
    return dict(
        tags=[tag for tag, _ in blocks], positions={k: values.index(v) for k, v in sample.items()}
    )


def detail_matches(
    tab: OfflinePage,
    expected: dict[str, str],
    removed: list[str],
    layout: dict[str, Any] | None = None,
) -> bool:
    """Match the frozen layout or exact visible label/value pairs. Never fall back."""
    text = tab.page.locator("body").inner_text()
    if any(old in text for old in removed):
        return False
    if layout is not None:
        blocks = _blocks(tab)
        if [tag for tag, _ in blocks] != layout["tags"] or set(layout["positions"]) != set(
            expected
        ):
            raise ValueError("Review changed detail layout")
        values = [value for _, value in blocks]
        return all(
            values.count(v) == 1 and values[layout["positions"][k]] == v
            for k, v in expected.items()
        )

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
