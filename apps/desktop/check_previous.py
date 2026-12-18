"""Exercise an older built UI against the same isolated browser storage."""
import os
from pathlib import Path

from playwright.sync_api import Page


def verify_previous(page: Page, desktop: bool) -> None:
    previous = Path(os.environ["TESTOS_PREVIOUS_UI"]).resolve()
    dist = previous / ("apps/desktop/dist" if desktop else "apps/web/.next")
    assets = ("index.html", "app.js", "app.css") if desktop else ("server/app/new-test.html",)
    assert all((dist / asset).is_file() for asset in assets)
    # Same-origin replay, no import of the user's real storage. Do not dispatch any test.
    def snapshot() -> dict[str, str]:
        data = page.evaluate("""() => Object.fromEntries(Object.entries(localStorage)
          .filter(([k])=>k.endsWith(".proofs")||k.endsWith(".flows")||
                          k.startsWith("testos.project-index.")))""")
        assert isinstance(data, dict)
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in data.items())
        return data

    before = snapshot()
    assert any(k.endswith(".proofs") for k in before)
    original = page.url
    if desktop:
        page.route("**/app.js", lambda r: r.fulfill(path=dist / "app.js"))
        page.route("**/app.css", lambda r: r.fulfill(path=dist / "app.css"))
        page.route("**/index.html", lambda r: r.fulfill(path=dist / "index.html"))
    page.goto(original)
    if desktop:
        page.locator(".os-rail").get_by_text("新建测试", exact=True).click()
    page.locator("details:has(.wf-result)").first.locator(":scope > summary").click()
    assert not page.locator(".px-switch").count()
    page.locator(".wf-result").filter(has_text="BLOCK").first.wait_for()
    page.locator(".wf-row").first.click()
    page.locator(".wf-node").first.wait_for()
    assert snapshot() == before
    if desktop:
        for path in ("app.js", "app.css", "index.html"):
            page.unroute("**/" + path)
    print("Previous UI read the failure and version without changing original records", flush=True)
