"""Built-in local transport for a reviewed, disposable HTTP service with a SQLite copy."""

import hashlib
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
from testos_contracts.browser_case import BrowserSite
from testos_gui.browser_case import OfflinePage
from testos_gui.site_forms import credentials
from testos_gui.tour import AXE_SHA, DEFAULT_AXE

from .form_check import digest, image
from .local_api import decode
from .local_fixture import Fixture

Row = dict[str, Any]


def profile(path: Path, pin: str, fixture: str, role: str) -> Row:
    if path.suffix == ".py":
        return {}
    if path.suffix != ".json" or digest(path) != pin:
        raise ValueError("Review the local site profile")
    spec = BrowserSite.model_validate(decode(path.read_bytes()))
    if digest(path) != pin or spec.fixture != fixture or spec.role != role:
        raise ValueError("Review the site, role and disposable copy together")
    # Keep existing site profiles and replay fingerprints byte-compatible.
    site = spec.model_dump(exclude=set() if spec.learn_detail else {"learn_detail"})
    return dict(site=site, label_engine=AXE_SHA)


def effect(site: Row) -> str:
    login = "One login GET and one login POST. " if site["login"] else "No login. "
    return (
        f"Only the approved disposable app at http://127.0.0.1:{site['port']}. "
        "Confirm it uses this exact copy and has no outside effects. "
        "TestOS restores only this SQLite copy. " + login
    )


class Connection:
    def __init__(self, spec: BrowserSite, client: httpx.Client, copy: Fixture):
        self.spec, self.client, self.copy = spec, client, copy
        self.axe = Path(os.getenv("TESTOS_AXE_PATH", DEFAULT_AXE)).read_bytes()

        if hashlib.sha256(self.axe).hexdigest() != AXE_SHA:
            raise ValueError("Check the label engine")

    def send(self, path: str, body: bytes | None = None) -> Row:
        if not re.fullmatch(r"/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]*", path):
            raise ValueError("Expected a local path")
        self.copy.check()
        with self.client.stream(
            "GET" if body is None else "POST",
            path,
            content=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"}
            if body is not None
            else {},
        ) as res:
            if res.headers.get("content-encoding", "identity") != "identity":
                raise ValueError("Unsupported encoding")
            data = bytearray()
            for block in res.iter_raw():
                if len(data) + len(block) > 2_000_000:
                    raise ValueError("Unexpected page size")
                data.extend(block)
            return dict(
                status=res.status_code,
                media=res.headers.get("content-type", "").split(";")[0].lower(),
                body=data.decode("utf-8") if body is None else "",
            )

    def login(self, browser: Any, log: Row) -> None:
        path = self.spec.login
        if path is None:
            return
        user = os.environ["TESTOS_FIXTURE_USER"]
        password = os.environ["TESTOS_FIXTURE_PASSWORD"]
        if not (0 < len(user) <= 80 and 0 < len(password) <= 128):
            raise ValueError("Use synthetic fixture credentials")
        state: Row = {}
        log["session"] = state
        before = image(self.copy)
        page = self.send(path)
        state["get"] = page["status"]
        if page["status"] != 200 or page["media"] != "text/html" or before != image(self.copy):
            raise ValueError("Failed login inspection")
        tab = OfflinePage(browser, csrf=self.spec.csrf)
        try:
            tab.load(path, page["body"])
            data = credentials(tab, path, user, password)
            old = dict(self.client.cookies)
            reply = self.send(path, data)
            state.update(
                post=reply["status"],
                cookie=bool(self.client.cookies) and old != dict(self.client.cookies),
            )
            if not self.spec.session_ok(log) or before != image(self.copy):
                raise ValueError("Unconfirmed login")
        finally:
            tab.context.close()


@contextmanager
def connect(scope: Row, copy: Fixture, browser: Any, log: Row) -> Iterator[Connection | None]:
    if "site" not in scope:
        yield None
        return
    site = BrowserSite.model_validate(scope["site"])
    with httpx.Client(
        base_url=f"http://127.0.0.1:{site.port}",
        trust_env=False,
        follow_redirects=False,
        headers={"Accept-Encoding": "identity"},
        timeout=5,
    ) as client:
        conn = Connection(site, client, copy)
        conn.login(browser, log)
        yield conn
