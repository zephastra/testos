"""Attach to one already running local page. TestOS never starts or resets the service."""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import typer
from testos_contracts.spa import PageRead, Selection, SpaSetup
from testos_kernel.form import evaluate

from .local_retest import read, write
from .project_scan import fingerprint as sha
from .spa import Boundary, attempt, events, execute, inspect_site, preview, verified_record
from .spa_connection import Running, load_connection
from .spa_flow import (
    generate,
    intent_inputs,
    observation_bundle,
    observed_relations,
    rehearsal,
    verify_selection,
)
from .spa_intake import bind, collect, inspect_controls
from .spa_setup import compile_review, offer, review
from .spa_storage import Row


class ReadBoundary(Boundary):
    """Propose simple same-origin GET paths locally. Never follow unapproved requests."""

    def handle(self, route: Any) -> None:
        req = route.request
        denied = len(self.events["denied"])
        super().handle(route)
        if len(self.events["denied"]) == denied or req.method != "GET":
            return
        path = urlsplit(req.url).path
        if (
            req.url.startswith(self.origin + "/")
            and not req.redirected_from
            and re.fullmatch(r"/(?:[a-zA-Z_-]{1,28}/){0,5}[a-zA-Z_-]{1,28}", path)
            and not re.search("secret|password|token|credential|session|cookie", path, re.I)
        ):
            candidates = self.events.setdefault("review_get", [])
            if len(candidates) < 32 and path not in candidates:
                candidates.append(path)


@contextmanager
def chromium() -> Iterator[Any]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            yield browser
        finally:
            browser.close()


def survey(raw: Row, folder: Path, browser: Any) -> Row:
    target = raw["target"]
    url = urlsplit(target)
    origin = f"{url.scheme}://{url.netloc}"
    if (
        target != origin + url.path
        or not url.port
        or re.fullmatch(r"http://127\.0\.0\.1:[0-9]{4,5}", origin) is None
        or set(raw) - {"target", "reads", "assets"}
    ):
        raise ValueError("Use one local page")
    plan = PageRead(page=url.path or "/", reads=raw.get("reads", []), assets=raw.get("assets"))
    ev = events()
    guard = ReadBoundary(origin, plan, ev)
    folder.mkdir(parents=True)
    try:
        page = guard.page(browser, lambda ctx: None)
        try:
            page.wait_for_load_state("networkidle", timeout=8000)
            counts = {
                kind: page.locator(kind).count()
                for kind in ("input", "button", "form", "select", "textarea")
            }
        finally:
            page.context.close()
    finally:
        write(folder / "observation.json", ev)
    return dict(
        status="PARTIAL" if ev["denied"] or ev["gaps"] else "OBSERVED",
        controls=counts,
        blocked=len(ev["denied"]),
        review_get=ev.get("review_get", []),
        business="NOT_RUN",
        writes=0,
    )


def study(site: Any, plan: Any, obs: Row) -> Row:
    return dict(
        profile=site.setup.model_dump(mode="json"),
        source=site.revision(),
        plan=plan.model_dump(mode="json"),
        binding=site.binding,
        learned=site.learned,
        observation=obs,
    )


def baseline(site: Any) -> str:
    values, records = site.database()
    preserved = sha(records.pop("preserved"))
    return sha([values, preserved, {k: sha(v) for k, v in records.items()}])


def initial_observation(folder: Path, binding: str, obs: Row, storage: Row, acquired: Row) -> Row:
    """Require identical evidence except for late, unselected button hints."""
    saved = read(folder / "offer.json")
    initial = dict(obs, offer=dict(obs["offer"], buttons=saved["buttons"]))
    prior = read(folder / "discovery.json")
    if saved != offer(initial, storage) or prior != dict(
        binding=binding, packet=sha(saved), proof=sha([initial, storage, acquired])
    ):
        raise ValueError("Changed observation")
    return initial


def choose(selection: Path | None, reuse: Path | None) -> Row:
    if reuse is not None:
        review(reuse)
        return read(reuse / "setup/proposal.json")
    if selection is None:
        raise ValueError("Review current offer")
    return read(selection)


def prepare(
    app: Running, folder: Path, browser: Any, selection: Path | None, reuse: Path | None
) -> Row:
    p = app.policy
    if selection is None:
        folder.mkdir(parents=True)
    elif (folder / "draft.json").exists() or (folder / "run").exists():
        raise ValueError("Use a fresh folder")
    ev = events()
    planning = bool(selection or reuse)
    if planning and not (app.config.database and p.preserved):
        raise ValueError("Missing reviewed database baseline")
    try:
        if not app.config.database:
            obs, _ = inspect_controls(browser, app, p.scope, app.identity, ev)
            write(folder / "offer.json", obs["offer"])
            return dict(status="OBSERVED", business="NOT_RUN", database="UNAVAILABLE", writes=0)
        obs, storage, acquired = collect(
            browser,
            app,
            p.scope,
            app.identity,
            p.auth == "basic",
            p.columns,
            ev,
            reference=p.preserved is None,
        )
    finally:
        write(folder / ("planning.json" if planning else "observation.json"), ev)
    if p.preserved is None:
        reference = dict(
            status="REVIEW_BASELINE",
            preserved=acquired["preserved"],
            tables=sorted(storage["schema"]),
            business="NOT_RUN",
            writes=0,
        )
        write(folder / "reference.json", reference)
        return reference
    packet = offer(obs, storage)
    if selection is None:
        write(folder / "offer.json", packet)
        write(
            folder / "discovery.json",
            dict(binding=app.binding, packet=sha(packet), proof=sha([obs, storage, acquired])),
        )
    if not planning:
        return dict(status="CHOOSE", offer="offer.json", writes=0, business="NOT_RUN")
    initial = initial_observation(folder, app.binding, obs, storage, acquired)
    proposal = choose(selection, reuse)
    grant = bind(p.scope, acquired, obs, proposal, p.action)
    site, plan = app.learn(grant)
    if site.learned != storage or baseline(site) != app.seed:
        raise ValueError("Changed baseline")
    draft = compile_review(study(site, plan, obs), proposal)
    choice = Selection.model_validate(draft["choice"])
    verify_selection(plan, initial, obs, choice)
    if initial != obs:
        write(folder / "repeat-offer.json", packet)
    dry = events()
    try:
        wire = rehearsal(browser, site, plan, obs, choice, dry)
    finally:
        write(folder / "rehearsal.json", dry)
    facts = dict(
        wire=wire,
        storage=observed_relations(site, plan),
        login=acquired["login"],
        screen=p.scope.sign_in,
    )
    profile, _ = generate(grant, obs, proposal, facts, False, observed_only=True)
    site, plan = app.learn(profile)
    nonce = uuid4().hex
    site.binding = sha([site.binding, nonce])
    record = study(site, plan, obs)
    draft = compile_review(record, proposal)
    if reuse:
        previous = review(reuse)
        if any(previous[k] != draft[k] for k in ("plan", "learned", "selected", "choice", "order")):
            raise ValueError("Re-select controls for the changed workflow")
    (folder / "setup").mkdir()
    write(folder / "setup/proposal.json", proposal)
    write(folder / "observations.json", observation_bundle(obs, proposal, facts, True))
    write(folder / "inputs.json", intent_inputs(grant))
    write(folder / "study.json", record)
    write(folder / "draft.json", draft)
    write(
        folder / "attachment.json",
        dict(
            binding=app.binding,
            nonce=nonce,
            digest=sha(draft),
            previous=sha(review(reuse)) if reuse else None,
        ),
    )
    return dict(
        status="DRAFT",
        digest=sha(draft),
        writes=0,
        reused=bool(reuse),
        recovery=app.config.recovery,
        review="testos spa-draft",
    )


def attached(app: Running, folder: Path) -> tuple[Row, SpaSetup, Row]:
    draft = review(folder)
    link = read(folder / "attachment.json")
    expected = sha([app.binding, draft["profile"], draft["learned"]])
    if (
        not app.policy.preserved
        or app.config.recovery != "external"
        or link["binding"] != app.binding
        or link["digest"] != sha(draft)
        or sha([expected, link["nonce"]]) != draft["binding"]
        or draft["source"] != app.revision()
    ):
        raise ValueError("Review target, scope and recovery")
    profile = SpaSetup.model_validate_json(json.dumps(draft["profile"]))
    validate_draft(app, folder, profile)
    return draft, profile, link


def submit(app: Running, folder: Path, browser: Any, digest: str) -> Row:
    draft, profile, link = attached(app, folder)
    if digest != sha(draft):
        raise ValueError("Wrong approval")
    proposal = read(folder / "setup/proposal.json")
    run = folder / "run"
    run.mkdir()
    site, plan = app.learn(profile)
    site.binding = sha([site.binding, link["nonce"]])
    probe = events()
    try:
        live = inspect_site(browser, site, plan, probe)
    finally:
        write(run / "preflight.json", probe)
    if compile_review(study(site, plan, live), proposal) != draft or baseline(site) != app.seed:
        raise ValueError("Changed scope")
    scope = preview(site, plan, live, Selection.model_validate(draft["choice"]))
    ticket = attempt(scope, app.revision())
    approval = sha(ticket)
    write(run / "scope.json", scope)
    write(run / "pending-approved.json", dict(ticket=ticket, approval=approval))
    ev = events()
    try:
        execute(browser, site, scope, ticket, approval, ev)
    except Exception as exc:
        ev["gaps"].append(type(exc).__name__)
    pending = dict(ticket=ticket, evidence=ev, result=evaluate(scope, ev), draft=digest)
    write(run / "pending.json", pending)
    return dict(
        status="VERIFY_RESTORE",
        digest=sha(pending),
        writes=len(ev["writes"]),
        result=pending["result"],
        gaps=ev["gaps"],
    )


def verify_restore(app: Running, folder: Path, digest: str) -> Row:
    draft, profile, _ = attached(app, folder)
    run = folder / "run"
    item = verified_record(run / "pending.json", digest)
    if item["draft"] != sha(draft):
        raise ValueError("Changed pending evidence")
    scope = read(run / "scope.json")
    site = app.site(profile)
    site.learned = draft["learned"]
    if (
        scope["seed"] != app.seed
        or scope["origin"] != sha(app.origin)
        or any(scope[k] != draft[k] for k in ("plan", "binding", "choice", "order"))
        or item["ticket"]["source"] != app.revision()
    ):
        raise ValueError("Different target or baseline")
    restored = baseline(site)
    if restored != app.seed:
        return dict(status="RESTORE_MISMATCH", gate="INCONCLUSIVE", pending=digest)
    ev = item["evidence"]
    ev.update(recovery="RESTORED", restored=restored)
    record = dict(ticket=item["ticket"], evidence=ev, result=evaluate(scope, ev), pending=digest)
    write(run / "edit-approved.json", read(run / "pending-approved.json"))
    write(run / "edit.json", record)
    return dict(status="VERIFIED", digest=sha(record), result=record["result"], recovery="RESTORED")


def validate_draft(app: Running, folder: Path, profile: SpaSetup) -> None:
    # Recreate the plan from the live scope before credentials are sent to a saved route.
    p = app.policy
    obs = read(folder / "study.json")["observation"]
    proposal = read(folder / "setup/proposal.json")
    bundle = read(folder / "observations.json")
    facts = bundle["facts"]
    acquired = dict(login=facts["login"], sample=facts["storage"]["sample"])
    grant = bind(p.scope, acquired, obs, proposal, p.action)
    current, _ = generate(grant, obs, proposal, facts, False, observed_only=True)
    if (
        current != profile
        or bundle != observation_bundle(obs, proposal, facts, True)
        or read(folder / "inputs.json") != intent_inputs(grant)
    ):
        raise ValueError("Review current permissions")


def spa_attach(
    settings: Path,
    folder: Path,
    selection: Path | None = None,
    reuse: Path | None = None,
    approve: str | None = None,
    verify: str | None = None,
) -> None:
    """Inspect a running local page, approve one edit and verify owner recovery.

    Start with SETTINGS and a new FOLDER. Use --selection with a proposal file or
    --reuse with a previous draft directory. Inspect with spa-draft before
    --approve DIGEST. After external reset, use --verify PENDING_DIGEST.
    """
    phase = "Use a settings file and at most one action"
    try:
        settings, folder = settings.absolute(), folder.absolute()
        args = [selection, reuse, approve, verify]
        if sum(arg is not None for arg in args) > 1 or any(str(arg) == "" for arg in args):
            raise ValueError("One phase required")
        raw = read(settings)
        if "policy" not in raw:
            phase = "Use a local page URL and a fresh directory for observation only"
            if any(args):
                raise ValueError("No authorized edit")
            with chromium() as browser:
                result = survey(raw, folder, browser)
        else:
            phase = "Check the local target, policy and session or database environment references"
            app = Running(*load_connection(settings))
            if verify is not None:
                phase = "Check the pending digest, original policy, read access and owner recovery"
                result = verify_restore(app, folder, verify)
            else:
                phase = "Check Chromium, test account, authorized reads and read-only database"
                with chromium() as browser:
                    if approve is not None:
                        phase = "Check draft digest, external recovery and unused run directory"
                        result = submit(app, folder, browser, approve)
                    else:
                        if selection or reuse:
                            phase = "Check the reviewed baseline, current controls and selection"
                        result = prepare(
                            app,
                            folder,
                            browser,
                            selection.absolute() if selection else None,
                            reuse.absolute() if reuse else None,
                        )
    except Exception as exc:
        raise typer.BadParameter(f"{phase} ({type(exc).__name__})") from None
    typer.echo(json.dumps(result))
