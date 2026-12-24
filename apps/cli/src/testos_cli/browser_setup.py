"""Read two approved local pages and compile a reviewable native browser rule."""

import re
import secrets
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import typer
from testos_contracts.browser_case import (
    BrowserEntry,
    BrowserRule,
    BrowserSelection,
    BrowserSetup,
    BrowserSite,
    TextForm,
)
from testos_contracts.form import PUBLIC
from testos_gui.browser_case import OfflinePage
from testos_gui.site_forms import label_findings, sample_layout, sample_listing

from .browser_binding import bind_controls
from .browser_case import audit_hash, baseline, emit_browser, projection, store, survey
from .browser_site import connect, effect, profile
from .form_check import digest, exchange, image
from .guided import Reads
from .local_fixture import Fixture
from .local_retest import read, write
from .local_verification import browser_pin
from .project_scan import fingerprint as sha

if TYPE_CHECKING:
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations

Row = dict[str, Any]
VERSION = "browser-setup/1"


class Gap(ValueError):
    """Stable reason suitable for a local report. Never include page content."""


def edit_route(path: str, sample: int) -> str:
    parts = path.split("/")
    if parts.count(str(sample)) != 1:
        raise Gap("need_one_sample_id_segment")
    parts[parts.index(str(sample))] = "{id}"
    return "/".join(parts)


def scan(
    scope: BrowserEntry,
    copy: Fixture,
    tab: OfflinePage,
    get: Callable[[str], str],
    folder: Path,
    axe: bytes | None = None,
    site: BrowserSite | None = None,
) -> Row:
    """The caller owns the fixture lease and recovery. No page decides what to fetch."""

    def load(url: str) -> str:
        before = image(copy)
        body = get(url)
        if image(copy) != before:
            raise Gap("read_changed_database")
        return body

    entry = load(scope.entry)
    tab.load(scope.entry, entry)
    if not scope.pages:
        # Local candidates only. No follow-up request or model disclosure.
        hrefs = tab.page.locator("a[href]").evaluate_all(
            "links=>links.slice(0,128).map(a=>a.getAttribute('href'))"
        )
        return dict(
            links=sorted(
                {
                    p
                    for p in hrefs
                    if p != scope.entry
                    and len(p) <= 128
                    and re.fullmatch(r"/[a-zA-Z0-9_/-]*", p)
                    and "//" not in p
                    and not PUBLIC.search(p)
                    and tab.can_follow(p)
                }
            )
        )
    if not isinstance(scope, BrowserSetup) or not all(tab.can_follow(p) for p in scope.pages):
        raise Gap("review_missing_or_ambiguous_links")

    forms: dict[str, TextForm] = {}
    controls: dict[str, dict[str, str]] = {}
    pages: Row = {}
    paths: dict[str, str] = {}
    roles: dict[str, str] = {}
    prior: dict[str, str] = {}

    def inspect(path: str) -> Row:
        if pages:
            tab.load(scope.entry, entry)
        tab.load(path, load(path), follow=True)
        try:
            form, values, labels = tab.observe_text(path, scope.captions)
        except ValueError as exc:
            raise Gap("review_native_text_form") from exc
        if not any(values.values()):
            op = "create"
        elif all(values.values()):
            op = "update"
            prior.update({name: sha(v) for name, v in values.items()})
        else:
            raise Gap("need_distinct_nonempty_sample")
        if op in forms:
            raise Gap("need_blank_and_reference_forms")
        fields = []
        names = {}
        flagged = label_findings(tab, form, axe) if axe else []
        for control in form.controls:
            code = "f" + secrets.token_hex(6)
            names[code] = control.name
            fields.append(
                dict(
                    id=code,
                    tag=control.tag,
                    required=control.shape.required,
                    caption=labels.get(control.name),
                    **({"finding": "label"} if control.name in flagged else {}),
                )
            )
        secrets.SystemRandom().shuffle(fields)
        page = "p" + secrets.token_hex(5)
        pages[page] = dict(state="blank" if op == "create" else "populated", controls=fields)
        paths[op], roles[op], forms[op], controls[op] = path, page, form, names
        return dict(page=page, shape=sha(form.model_dump()))

    gaps: list[Gap] = []

    def checked(path: str) -> Row:
        try:
            return inspect(path)
        except Gap as exc:
            gaps.append(exc)
            raise

    reads = Reads(
        folder,
        {
            "inspect_first": lambda: checked(scope.pages[0]),
            "inspect_second": lambda: checked(scope.pages[1]),
        },
    )
    try:
        reads.read("inspect_first")
        reads.read("inspect_second")
    except ValueError:
        if gaps:
            raise gaps[0] from None
        raise
    target = scope.model_dump(exclude={"pages", "columns", "captions"})
    target.update(create=paths["create"], edit=edit_route(paths["update"], scope.sample))
    # Query only the reviewed projection. The independent example must prove every mapping.
    try:
        provisional = BrowserRule(**target, fields={c: c for c in scope.columns})
        rows = projection(copy, provisional)
    except ValueError as exc:
        raise Gap("review_paths_and_result_columns") from exc
    sample = rows.get(scope.sample, {})
    if not sample or not all(sample.values()) or len(set(sample.values())) != len(sample):
        raise Gap("need_distinct_nonempty_sample")
    by_value = {sha(value): column for column, value in sample.items()}
    try:
        assignments = {
            code: by_value[prior[name]]
            for group in controls.values()
            for code, name in group.items()
        }
        rule = bind_controls(target, forms, controls, assignments, prior, sample)
    except (KeyError, ValueError) as exc:
        raise Gap("sample_does_not_prove_mapping") from exc
    selection = BrowserSelection(**roles, assignments=assignments)
    extra: Row = {}
    if site:
        site.validate_rule(rule)
        if site.learn_detail and site.detail:
            detail = site.detail.format(id=scope.sample)
            tab.load(scope.entry, entry)
            listing = sample_listing(tab, paths["update"], detail, sample)
            if not listing:
                raise Gap("review_sample_listing")
            tab.load(detail, load(detail), follow=True)
            layout = sample_layout(tab, sample)
            if not layout:
                raise Gap("review_sample_detail")
            extra["readback"] = dict(listing=listing, layout=layout)
    return dict(
        **extra,
        rule=rule.model_dump(),
        forms={k: v.model_dump() for k, v in forms.items()},
        baseline=baseline(projection(copy, rule)),
        offer=dict(pages=pages, columns=sorted(scope.columns)),
        selection=selection.model_dump(),
        audit_id=reads.id,
        audit=audit_hash(folder, dict(audit_id=reads.id)),
    )


def fill_plan(obs: Row, proposal: Row, *, require_labels: bool = False) -> Row:
    """Translate anonymous IDs only after checking the full independently proved mapping."""
    rule = validate_choice(obs, proposal)
    names = {col: name for name, col in rule.fields.items()}
    order, findings, captions = {}, {}, {}
    offered = obs["offer"]["pages"]
    sequence = proposal.get("order")
    if sequence is not None and (
        not isinstance(sequence, list)
        or not all(isinstance(k, str) for k in sequence)
        or sorted(sequence) != sorted(proposal["assignments"])
    ):
        raise Gap("choose_each_observed_control_once")
    for op in ("create", "update"):
        controls = offered[proposal[op]]["controls"]
        mapping = {c["id"]: names[proposal["assignments"][c["id"]]] for c in controls}
        findings[op] = sorted(mapping[c["id"]] for c in controls if c.get("finding") == "label")
        if require_labels:
            captions[op] = {mapping[c["id"]]: c["caption"] for c in controls}
            if not all(captions[op].values()):
                raise Gap("review_public_captions")
        order[op] = (
            [mapping[i] for i in sequence if i in mapping]
            if sequence
            else [c["name"] for c in obs["forms"][op]["controls"]]
        )
        if sorted(order[op]) != sorted(rule.fields):
            raise Gap("missing_control")
    return dict(
        order=order, findings=findings, **({"captions": captions} if require_labels else {})
    )


def validate_choice(observation: Row, proposal: Row) -> BrowserRule:
    """Do not use a model's proposed mapping unless every field has independent proof."""
    selected = BrowserSelection.model_validate({k: v for k, v in proposal.items() if k != "order"})
    if selected.model_dump() != observation["selection"]:
        raise Gap("unverified_page_or_field_selection")
    return BrowserRule.model_validate(observation["rule"])


def register_tools(
    server: "FastMCP",
    readonly: "ToolAnnotations",
    observe: Callable[[], Row],
    *,
    on_draft: Callable[[Row], None] | None = None,
) -> None:
    """Only reviewed descriptions and anonymous choices cross the MCP boundary."""

    @server.tool(annotations=readonly)
    def get_browser_forms() -> dict[str, Any]:
        """Read anonymous form IDs, control types, approved captions and result columns."""
        try:
            return dict(observe()["offer"])
        except Exception:
            return dict(status="INCOMPLETE", execution="NOT_RUN")

    @server.tool(annotations=readonly)
    def draft_browser_setup(
        create: str, update: str, assignments: dict[str, str], order: list[str] | None = None
    ) -> dict[str, Any]:
        """Map every control ID to a column. Optionally order all IDs for filling. No writes."""
        try:
            choice = dict(create=create, update=update, assignments=assignments)
            obs = observe()
            if order is not None:
                choice["order"] = order
                fill_plan(obs, choice)
            else:
                validate_choice(obs, choice)
            if on_draft:
                on_draft(choice)
            return dict(status="DRAFT", selection_sha=sha(choice), execution="NOT_RUN")
        except Exception:
            return dict(status="INCOMPLETE", execution="NOT_RUN")


def setup_paths(request: Row) -> list[str]:
    scope = request["scope"]
    paths = [scope["entry"], *scope["pages"]]
    site = request.get("site", {})
    if site.get("learn_detail") and scope["pages"]:
        detail = site["detail"].format(id=scope["sample"])
        if detail in paths or detail == site.get("login"):
            raise Gap("review_sample_detail")
        paths.append(detail)
    return paths


def setup(root: Path, fixture: str, adapter: str, scope: BrowserEntry, approve: str = "") -> Row:
    root = root.resolve(strict=True)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}\.(py|json)", adapter):
        raise Gap("review_local_adapter")
    copy = Fixture(root, fixture)
    if (root / adapter).stat().st_size > 256000:
        raise Gap("review_local_adapter")
    code = digest(root / adapter)
    engine, exe = browser_pin()
    rid = approve.partition(".")[0] if approve else uuid4().hex
    folder = store(root, rid)
    request = dict(
        format=VERSION,
        id=rid,
        project=sha(str(root)),
        fixture=copy.binding,
        adapter=adapter,
        adapter_sha=code,
        scope=scope.model_dump(),
        python=sys.version,
        browser=engine,
        **profile(root / adapter, code, fixture, scope.role),
    )
    paths = setup_paths(request)
    ticket = rid + "." + sha(request)
    if not approve:
        return dict(
            status="PREVIEW",
            request=request,
            approve=ticket,
            writes=[],
            execution="NOT_RUN",
            reads=paths,
            effect=effect(request["site"]) + "No business submissions."
            if "site" in request
            else "Runs the reviewed adapter as your OS user. GET only. "
            "Only a disposable SQLite copy can be restored. No model calls.",
        )
    if approve != ticket:
        raise Gap("changed_read_scope")
    trail: list[str] = []

    def get(path: str) -> str:
        if path not in paths or path in trail:
            raise Gap("unexpected_request")
        trail.append(path)
        if digest(root / adapter) != code:
            raise Gap("changed_connection")
        reply = (
            connection.send(path)
            if connection
            else exchange(root / adapter, code, copy.work, scope.role, path)
        )
        if reply["status"] != 200 or reply["media"] != "text/html" or not reply["body"]:
            raise Gap("expected_html")
        return str(reply["body"])

    report: Row = dict(
        request=request,
        status="INCOMPLETE",
        execution="NOT_RUN",
        reads=trail,
        recovery="NOT_RUN",
        writes=[],
    )
    result: Row | None = None
    from playwright.sync_api import sync_playwright

    with copy.exclusive():
        folder.mkdir(parents=True, exist_ok=False)
        write(folder / "setup-approved.json", request)
        copy.begin(rid)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=exe)
                try:
                    with connect(request, copy, browser, report) as connection:
                        tab = OfflinePage(
                            browser, csrf=connection.spec.csrf if connection else None
                        )
                        result = scan(
                            scope,
                            copy,
                            tab,
                            get,
                            folder,
                            connection.axe if connection else None,
                            connection.spec if connection else None,
                        )
                finally:
                    browser.close()
        except Gap as exc:
            report["gap"] = str(exc)
        except KeyboardInterrupt:
            report["gap"] = "inspection_interrupted"
            raise
        except Exception:
            report["gap"] = "inspection_interrupted"
        finally:
            try:
                report["recovery"] = copy.restore()
            except Exception:
                report.update(recovery="FAILED", gap="fixture_recovery_required")
            if report["recovery"] != "UNCHANGED":
                report.setdefault("gap", "read_changed_database")
            if result is None:
                report.setdefault("gap", "inspection_interrupted")
            if "gap" not in report:
                report.update(status="DRAFT" if scope.pages else "REVIEW_LINKS", observed=result)
            write(folder / "setup.json", report)
    return dict(report, ref=rid + ":" + sha(report))


def opened(root: Path, ref: str) -> Row:
    root = root.resolve(strict=True)
    rid, _, pin = ref.partition(":")
    folder = store(root, rid)
    row = read(folder / "setup.json")
    req = row["request"]
    if (
        sha(row) != pin
        or req != read(folder / "setup-approved.json")
        or req["id"] != rid
        or req["project"] != sha(str(root))
        or req["format"] != VERSION
        or row["status"] != "DRAFT"
        or row["recovery"] != "UNCHANGED"
        or row["reads"] != setup_paths(req)
        or bool(req.get("site", {}).get("learn_detail")) != bool(row["observed"].get("readback"))
        or row["observed"]["audit"] != audit_hash(folder, row["observed"])
        or "site" in req
        and not BrowserSite.model_validate(req["site"]).session_ok(row)
    ):
        raise Gap("unverified_setup")
    return row


def bind(root: Path, ref: str, choice: Row | None = None, approve: str = "") -> Row:
    row = opened(root, ref)
    req, obs = row["request"], row["observed"]
    selected = obs["selection"] if choice is None else choice
    rule = validate_choice(obs, selected)
    if "order" in selected and "site" not in req:
        raise Gap("field_order_requires_local_site")
    return survey(
        root,
        req["fixture"]["id"],
        req["adapter"],
        rule,
        approve,
        setup_ref=ref,
        selection=selected if "site" in req else None,
    )


def browser_setup(
    scope: Path,
    fixture: str,
    adapter: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = "",
) -> None:
    """Preview local GETs. Omit pages for links only, or review two exact form links."""
    try:
        data = read(scope)
        spec = BrowserEntry if set(data) <= {"entry", "role", "pages"} else BrowserSetup
        row = setup(project, fixture, adapter, spec.model_validate(data), approve)
    except Gap as exc:
        raise typer.BadParameter(str(exc)) from None
    except Exception:
        raise typer.BadParameter("Review public scope JSON, browser, adapter and copy") from None
    if row["status"] == "DRAFT":
        # The full record stays local. Keep the agent's description free of the answer.
        row["observed"] = {k: v for k, v in row["observed"].items() if k in {"rule", "readback"}}
        row["next"] = "Review the rule and preview browser-bind with this ref."
    elif row["status"] == "REVIEW_LINKS":
        row["next"] = (
            "Review two direct links, one blank and one for a synthetic sample. "
            "Add pages, sample, source, table, key and columns to the scope and preview again."
        )
    emit_browser(row)


def browser_bind(
    ref: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    choice: Path | None = None,
    approve: str = "",
) -> None:
    """Preview or approve the existing read-only survey from a verified setup draft."""
    try:
        row = bind(project, ref, read(choice) if choice is not None else None, approve)
    except Gap as exc:
        raise typer.BadParameter(str(exc)) from None
    except Exception:
        raise typer.BadParameter("Check draft, environment, approval and agent selection") from None
    emit_browser(row)
