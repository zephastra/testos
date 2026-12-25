"""Run one approved same-origin edit inside an operator-managed disposable service."""

import json
import re
from contextlib import suppress
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit
from uuid import uuid4

import typer
from testos_contracts.spa import PageRead, Selection, SpaEdit, SpaIntake
from testos_gui.spa import discover, edit, read_fields
from testos_kernel.form import evaluate

from .local_api import decode
from .local_retest import read
from .project_scan import fingerprint as sha

Row = dict[str, Any]


class ReadScope(Protocol):
    page: str
    reads: list[str]
    assets: str
    refresh: str | None
    suppress: list[str]


class Boundary:
    def __init__(self, origin: str, plan: SpaEdit | SpaIntake | PageRead | ReadScope, events: Row):
        if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{4,5}", origin):
            raise ValueError("Local origin required")
        self.origin = origin
        self.plan = plan
        self.events = events
        self.armed = False

    def arm(self) -> None:
        if not isinstance(self.plan, SpaEdit):
            raise ValueError("A discovery scope cannot authorize writes")
        if self.events["denied"] or self.events["writes"] or self.events["gaps"] or self.armed:
            raise ValueError("Review unexpected requests")
        self.armed = True

    def handle(self, route: Any) -> None:
        req = route.request
        dest = urlsplit(req.url)
        path = dest.path
        event = dict(method=req.method, route=sha(path))
        self.events["requests"].append(event)
        try:
            if (
                len(self.events["requests"]) <= 450
                and req.url.startswith(self.origin + "/")
                and not req.redirected_from
                and not re.search(r"[%\\]|\.\.", path)
            ):
                if (
                    req.method == "GET"
                    and not (isinstance(self.plan, PageRead) and dest.query)
                    and (
                        path == self.plan.page
                        or path in self.plan.reads
                        or (self.plan.assets and path.startswith(self.plan.assets + "/"))
                    )
                ):
                    response = route.fetch(max_redirects=0, timeout=12000)
                    if isinstance(self.plan, PageRead) and not response.ok:
                        self.events["gaps"].append("http_" + str(response.status))
                    route.fulfill(response=response)
                    return
                if isinstance(self.plan, PageRead):
                    self.events["denied"].append(event)
                    route.abort()
                    return
                if (
                    req.method == "POST"
                    and path == self.plan.refresh
                    and not dest.query
                    and self.events["refreshes"] < 4
                ):
                    self.events["refreshes"] += 1
                    route.fulfill(response=route.fetch(max_redirects=0, timeout=8000))
                    return
                if path in self.plan.suppress:
                    self.events["suppressed"].append(event)
                    route.abort()
                    return
                if (
                    self.armed
                    and isinstance(self.plan, SpaEdit)
                    and req.method == self.plan.method
                    and path == self.plan.endpoint
                    and not dest.query
                    and not self.events["writes"]
                ):
                    self.armed = False
                    raw = req.post_data_buffer or b""
                    if (
                        len(raw) <= 4096
                        and req.headers.get("content-type", "").split(";")[0] == "application/json"
                        and decode(raw) == self.plan.changes
                    ):
                        entry = dict(**event, body=sha(self.plan.changes))
                        self.events["writes"].append(entry)
                        response = route.fetch(max_redirects=0, timeout=8000)
                        entry["status"] = response.status
                        route.fulfill(response=response)
                        return
        except Exception as error:
            self.events["gaps"].append("transport_" + type(error).__name__)
        self.events["denied"].append(event)
        self.armed = False
        with suppress(Exception):
            route.abort()

    def page(self, browser: Any, login: Any) -> Any:
        ctx = browser.new_context(service_workers="block", accept_downloads=False, locale="en-US")
        ctx.route("**/*", self.handle)

        def reject_socket(socket: Any) -> None:
            self.events["gaps"].append("unexpected_socket")
            self.armed = False
            socket.close()

        ctx.route_web_socket("**/*", reject_socket)
        try:
            login(ctx)
            page = ctx.new_page()
            page.set_default_timeout(12000)
            page.goto(self.origin + self.plan.page, wait_until="domcontentloaded")
            return page
        except BaseException:
            ctx.close()
            raise


def events() -> Row:
    return dict(requests=[], writes=[], denied=[], suppressed=[], refreshes=0, gaps=[])


def inspect_site(browser: Any, lab: Any, plan: SpaEdit, ev: Row) -> Row:
    boundary = Boundary(lab.origin, plan, ev)
    page = boundary.page(browser, lab.login)
    try:
        observed = discover(page, plan)
        if (
            lab.api() != plan.before
            or lab.database()[0] != plan.before
            or ev["denied"]
            or ev["gaps"]
            or ev["writes"]
        ):
            raise ValueError("Unconfirmed sample")
        return observed
    finally:
        page.context.close()


def preview(lab: Any, plan: SpaEdit, obs: Row, choice: Selection) -> Row:
    choice.validate_against(plan, obs["proof"], obs["offer"]["buttons"])
    return dict(
        format=plan.version,
        plan=plan.model_dump(mode="json"),
        seed=lab.seed,
        origin=sha(lab.origin),
        binding=lab.binding,
        observation=obs,
        choice=choice.model_dump(),
        order=list(choice.fields),
    )


def attempt(scope: Row, source: str, parent: str = "") -> Row:
    return dict(scope=sha(scope), source=source, parent=parent, id=uuid4().hex)


def execute(browser: Any, lab: Any, scope: Row, ticket: Row, approval: str, ev: Row) -> None:
    plan = SpaEdit.model_validate_json(json.dumps(scope["plan"]))
    choice = Selection.model_validate(scope["choice"])
    obs = scope["observation"]
    if (
        scope != preview(lab, plan, obs, choice)
        or ticket["scope"] != sha(scope)
        or sha(ticket) != approval
        or ticket["source"] != lab.revision()
        or ev != events()
    ):
        raise ValueError("Review changed deployment or plan")
    boundary = Boundary(lab.origin, plan, ev)
    for phase in ("before", "after"):
        page = boundary.page(browser, lab.login)
        try:
            ui = read_fields(page, plan, obs)
            api = lab.api()
            row, projections = lab.database()
            ev[phase] = dict(
                ui=sha(ui),
                api=sha(api),
                database=sha(row),
                **{"db." + k: sha(v) for k, v in projections.items()},
            )
            if phase == "before":
                if not evaluate(scope, ev)["ready"]:
                    ev["gaps"].append("baseline_mismatch")
                    return
                ev["selection"] = sha(choice.model_dump())
                edit(page, plan, obs, choice, boundary.arm)
            page.wait_for_load_state("networkidle", timeout=7000)
        finally:
            boundary.armed = False
            page.context.close()


def verified_record(path: Path, pin: str, original: Path | None = None) -> Row:
    """Recheck a pinned edit, its scope, approval and optional failed parent offline."""
    # Keep symlinks visible to regular() while accepting relative CLI arguments.
    path = path.absolute()
    if original is not None:
        original = original.absolute()
    scope = read(path.parent / "scope.json")
    plan = SpaEdit.model_validate_json(json.dumps(scope["plan"]))
    choice = Selection.model_validate(scope["choice"])
    observation = scope["observation"]
    choice.validate_against(plan, observation["proof"], observation["offer"]["buttons"])
    if scope["format"] != plan.version or scope["order"] != list(choice.fields):
        raise ValueError("Unexpected plan")

    def checked(file: Path, expected: str) -> Row:
        record = read(file)
        ticket = record["ticket"]
        grant = read(file.with_name(file.stem + "-approved.json"))
        if (
            sha(record) != expected
            or ticket["scope"] != sha(scope)
            or grant != dict(ticket=ticket, approval=sha(ticket))
            or record["result"] != evaluate(scope, record["evidence"])
        ):
            raise ValueError("Unverified record")
        return record

    item = checked(path, pin)
    if "pending" in item:
        pending = checked(path.with_name("pending.json"), item["pending"])
        if (
            pending["ticket"] != item["ticket"]
            or "recovery" in pending["evidence"]
            or "restored" in pending["evidence"]
            or item["evidence"]
            != dict(pending["evidence"], recovery="RESTORED", restored=scope["seed"])
        ):
            raise ValueError("Recovery cannot replace the original edit evidence")
    parent = item["ticket"]["parent"]
    if parent:
        if original is None:
            raise ValueError("Supply the original failure")
        before = checked(original, parent)
        if before["result"]["gate"] != "BLOCK" or before["ticket"]["id"] == item["ticket"]["id"]:
            raise ValueError("Expected a separate failed run")
    elif original:
        raise ValueError("Unexpected parent")
    return item


def spa_result(record: Path, pin: str, original: Path | None = None) -> None:
    """Verify an isolated SPA edit by its saved record and SHA-256 reference, without a server."""
    try:
        item = verified_record(record, pin, original)
    except Exception:
        raise typer.BadParameter(
            "Check the plan, approval, record, digest and failed parent"
        ) from None
    typer.echo(
        json.dumps(
            dict(
                result=item["result"],
                recovery=item["evidence"].get("recovery"),
                parent=item["ticket"]["parent"],
            )
        )
    )
