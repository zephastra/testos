"""Read-only Trac control: check natural page drift and a self-resetting command selector."""

import json
import sys
from pathlib import Path

from compare import application
from playwright.sync_api import sync_playwright
from testos_gui.exercises import SELECTOR, SNAPSHOT
from testos_gui.surface import SURFACE


def audit(root):
    data = root.parent / "focused" / "trac"
    history = json.loads((data / "index.json").read_bytes())
    last = history["runs"][-1]
    plan = json.loads((data / last["id"] / "plan.json").read_bytes())
    assert last["label"] == "reversible"
    results = {}
    with application(root.parent, "trac", root, configured=True) as info, sync_playwright() as pw:
        origin = "http://127.0.0.1:" + str(info["port"])
        browser = pw.chromium.launch()

        def observe(path, selector=False):
            ctx = browser.new_context(service_workers="block")
            denied = []

            def gate(route):
                req = route.request
                if req.method != "GET" or req.url not in {
                    origin + p for p in [path, *plan["assets"]]
                }:
                    denied.append(req.method)
                    route.abort()
                    return
                response = route.fetch(max_redirects=0)
                assert response.status == 200
                route.fulfill(response=response)

            ctx.route("**/*", gate)
            ctx.route_web_socket("**/*", lambda ws: ws.close())
            page = ctx.new_page()
            page.goto(origin + path)
            page.wait_for_timeout(760)
            ctx.set_offline(True)
            before = page.evaluate(SURFACE, SELECTOR)
            snapshot = page.evaluate(SNAPSHOT, None)[0]
            text = page.locator("body").inner_text().splitlines()
            if selector:
                # New filter controls move this element. Keep the original DOM identity.
                control = page.locator(SELECTOR).nth(21).element_handle()
                assert control.evaluate(
                    "e=>e.localName==='select' && e.name.startsWith('add_filter_')"
                )
                first, next_index = control.evaluate("""e=>[e.selectedIndex,
                  Array.from(e.options).find(o=>!o.selected&&!o.matches(':disabled')).index]""")
                control.select_option(index=next_index)
                page.wait_for_timeout(300)
                extra = page.evaluate(SURFACE, SELECTOR)["controls"] - before["controls"]
                reset = control.evaluate("e=>e.selectedIndex") == first
                results["filter"] = dict(
                    reset=reset, new_controls=extra, network_requests=len(denied)
                )
                (root / "index.json").write_text(json.dumps(results, indent=2))
                assert reset and extra > 0
            ctx.close()
            assert not denied
            return before, snapshot, text

        for path in ("/wiki", "/wiki/WikiStart", "/wiki/TitleIndex"):
            a, b, c = observe(path)
            d, e, f = observe(path)
            results[path] = dict(
                same_surface=a == d,
                same_snapshot=b == e,
                same_body=c == f,
                changed_lines=sum(i != j for i, j in zip(c, f, strict=False))
                + abs(len(c) - len(f)),
            )
        observe("/query", True)
        browser.close()
    (root / "index.json").write_text(json.dumps(results, indent=2))
    print(results)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    folder = Path(sys.argv[1]).resolve()
    folder.mkdir()
    audit(folder)
