"""Draft one authorized edit from authenticated observations. Never dispatch a trial edit."""

import json
import posixpath
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import typer
from testos_contracts.spa import Selection, SpaEdit, SpaSetup
from testos_gui.spa import discover, edit

from .local_api import decode
from .local_retest import read, write
from .project_scan import fingerprint as sha
from .spa import Boundary
from .spa_setup import LearnedSite, candidates
from .spa_storage import Row, snapshot


class Rehearsal(Boundary):
    """Keep the existing GET/refresh limits. Abort every proposed business write."""

    def __init__(self, origin: str, plan: SpaEdit, ev: Row):
        super().__init__(origin, plan, ev)
        self.paths: set[str] = set()
        self.assets: set[str] = set()
        self.blocked: set[str] = set()
        self.renewals: set[str] = set()
        self.pending = False
        self.proposed: Row = {}

    def arm(self) -> None:
        raise ValueError("Discovery cannot arm a write")

    def intercept(self) -> None:
        if self.pending or self.proposed or self.events["denied"] or self.events["gaps"]:
            raise ValueError("Review discovery")
        self.pending = True

    def handle(self, route: Any) -> None:
        req = route.request
        dest = urlsplit(req.url)
        path = dest.path
        if self.pending and req.method in ("PUT", "PATCH") and path == self.plan.endpoint:
            self.pending = False
            try:
                raw = req.post_data_buffer or b""
                if (
                    req.url == self.origin + path
                    and not req.redirected_from
                    and len(raw) <= 4096
                    and len(self.events["requests"]) < 450
                    and req.headers.get("content-type", "").split(";")[0] == "application/json"
                    and decode(raw) == self.plan.changes
                ):
                    self.proposed = {"method": req.method, "endpoint": path}
            finally:
                route.abort()
            return
        super().handle(route)
        if self.events["denied"] or self.events["gaps"]:
            return
        if req.method == "GET":
            if path.startswith(self.plan.assets + "/"):
                self.assets.add(path)
            elif path != self.plan.page:
                self.paths.add(path)
        elif path == self.plan.refresh:
            self.renewals.add(path)
        elif path in self.plan.suppress:
            self.blocked.add(path)


def login_shape(browser: Any, site: LearnedSite, screen: str) -> Row:
    """Submit two disposable markers only to the local interceptor, never the service."""
    from playwright.sync_api import TimeoutError as Expired

    spec = site.setup
    if not re.fullmatch(r"/[A-Za-z0-9_/-]{1,128}", screen):
        raise ValueError("Unapproved sign-in page")
    ctx = browser.new_context(service_workers="block", accept_downloads=False, locale="en-US")
    identity = uuid4().hex + "@example.invalid"
    secret = uuid4().hex
    captured: list[Row] = []
    attempts = 0

    def block(route: Any) -> None:
        nonlocal attempts
        req = route.request
        attempts += 1
        path = urlsplit(req.url).path
        if attempts <= 200 and req.url.startswith(site.origin + "/") and not req.redirected_from:
            if (
                req.method == "GET"
                and (path in spec.reads or path == screen or path.startswith(spec.assets + "/"))
                and (
                    "%" not in path
                    and "\\" not in path
                    and ".." not in path
                    and identity not in req.url
                    and secret not in req.url
                )
            ):
                route.fulfill(response=route.fetch(max_redirects=0, timeout=10000))
                return
            if req.method == "POST" and req.url == site.origin + spec.login.path:
                try:
                    raw = req.post_data_buffer or b""
                    data = decode(raw) if len(raw) <= 4096 else {}
                    user = [k for k, v in data.items() if v == identity]
                    pwd = [k for k, v in data.items() if v == secret]
                    if len(user) == len(pwd) == 1:
                        names: Row = dict(path=path, identity=user[0], password_key=pwd[0])
                        if spec.login.option:
                            option, expected = spec.login.option
                            if data.get(option) == expected:
                                names["option"] = [option, data[option]]
                        captured.append(names)
                except ValueError:
                    pass
        route.abort()

    try:
        ctx.route("**/*", block)
        ctx.route_web_socket("**/*", lambda ws: ws.close())
        page = ctx.new_page()
        page.set_default_timeout(6000)
        page.goto(site.origin + screen, wait_until="domcontentloaded", timeout=12000)
        pwd = page.locator("input[type=password]:visible")
        pwd.first.wait_for()
        user = page.locator(
            "input[type=email]:visible,input[type=text]:visible,input:not([type]):visible"
        )
        if pwd.count() != 1 or user.count() != 1:
            return {}
        user.fill(identity)
        pwd.fill(secret)
        with page.expect_request(lambda r: r.method == "POST", timeout=4000):
            pwd.press("Enter")
        page.wait_for_timeout(200)
        return captured[0] if len(captured) == 1 else {}
    except Expired:
        return {}
    finally:
        ctx.close()


def rehearsal(
    browser: Any, site: LearnedSite, plan: SpaEdit, obs: Row, choice: Selection, ev: Row
) -> Row:
    boundary = Rehearsal(site.origin, plan, ev)
    page = boundary.page(browser, site.login)
    try:
        fresh = discover(page, plan)
        if fresh != obs:
            ev["repeat_offer"] = fresh["offer"]
        verify_selection(plan, obs, fresh, choice)
        # A delayed, suppressed request must never gain permission to run.
        if plan.suppress and not boundary.blocked:
            for _ in range(32):
                page.wait_for_timeout(1000)
                if boundary.blocked:
                    break
        before = site.database()
        if site.api() != plan.before or before[0] != plan.before:
            raise ValueError("Changed before rehearsal")
        edit(page, plan, obs, choice, boundary.intercept, intercepted=True)
        page.wait_for_timeout(300)
        if (
            ev["denied"]
            or ev["writes"]
            or ev["gaps"]
            or boundary.proposed != dict(endpoint=plan.endpoint, method=plan.method)
            or site.database() != before
            or site.api() != plan.before
            or plan.endpoint not in boundary.paths
        ):
            raise ValueError("Review blocked edit and readbacks")
        return dict(
            **boundary.proposed,
            reads=sorted(boundary.paths),
            assets=sorted({p.rsplit("/", 1)[0] for p in boundary.assets}),
            suppress=sorted(boundary.blocked),
            refresh=sorted(boundary.renewals),
        )
    finally:
        page.context.close()


def verify_selection(plan: SpaEdit, obs: Row, fresh: Row, choice: Selection) -> None:
    """Pin all field evidence and the unique submit. Unselected hints can arrive late."""
    old, new = obs["offer"], fresh["offer"]
    for item in (obs, fresh):
        buttons = item["offer"]["buttons"]
        choice.validate_against(plan, item["proof"], buttons)
        if list(buttons.values()).count(plan.submit) != 1:
            raise ValueError("Ambiguous submit")
    if (
        obs["proof"] != fresh["proof"]
        or old["fields"] != new["fields"]
        or old["change"] != new["change"]
        or any(
            old["buttons"][k] != new["buttons"][k]
            for k in old["buttons"].keys() & new["buttons"].keys()
        )
    ):
        raise ValueError("Changed browser observation")


def observed_relations(site: LearnedSite, plan: SpaEdit) -> Row:
    """Independently find the edited record and related tables in the permitted sample."""
    binding = site.learned
    schema, rows = snapshot(site.lab.sql, site.setup, site.projection)
    table = binding["table"]
    key = schema[table]["primary"]
    related = {table}
    found: list[int] = []
    for path, obj in candidates(site.fetch()):
        if path == binding["path"] and all(obj.get(k) == v for k, v in plan.before.items()):
            found.extend(
                r[key]
                for r in rows[table]
                if r[key] == obj.get(key)
                and all(r[col] == plan.before[k] for k, col in binding["columns"].items())
            )
    if found != [site.setup.sample]:
        raise ValueError("Unconfirmed sample")
    for name, spec in schema.items():
        for _, other, _ in spec["references"]:
            if name == table or other == table:
                related.update([name, other])
        # Conventional names give candidates only, never a foreign-key guarantee.
        match = f"{table}_{key}".casefold()
        ids = {v[key] for v in rows[table]}
        for column in spec["columns"]:
            if (
                column.casefold() == match
                and rows[name]
                and all(type(item[column]) is int and item[column] in ids for item in rows[name])
            ):
                related.add(name)
    return dict(
        tables=sorted(related), sample=found[0], related_reads=related_reads(site, schema, rows)
    )


def related_reads(site: LearnedSite, schema: Row, rows: Row) -> list[str]:
    """Confirm only granted collection and direct parent reads for this record."""
    binding = site.learned
    table = binding["table"]
    path = site.setup.endpoint.rsplit("/", 2)
    if len(path) != 3 or path[1:] != [table, str(site.setup.sample)]:
        return []
    approved = set(site.setup.reads)
    confirmed = []
    relations = [(table, site.setup.sample)]
    relations.extend(
        (parent, binding["references"][column]) for column, parent, _ in schema[table]["references"]
    )
    for name, identity in relations:
        if type(identity) is not int:
            continue
        key = schema[name]["primary"]
        (expected,) = [row for row in rows[name] if row[key] == identity]
        collection = f"{path[0]}/{name}"
        for route in (collection, f"{collection}/{identity}"):
            if route not in approved or route == site.setup.endpoint or route in confirmed:
                continue
            obj: Any = site.read_json(route)
            for part in binding["path"]:
                obj = obj[part]
            records = obj if isinstance(obj, list) else [obj]
            matched = [r for r in records if isinstance(r, dict) and r.get(key) == identity]
            if len(matched) != 1 or not all(
                k in matched[0] and type(matched[0][k]) is type(v) and matched[0][k] == v
                for k, v in expected.items()
                if not isinstance(v, dict)
            ):
                raise ValueError("Unconfirmed related record")
            confirmed.append(route)
    return sorted(confirmed)


def leaves(data: Any, path: str = "") -> Row:
    if isinstance(data, (list, dict)):
        children = data.items() if isinstance(data, dict) else enumerate(data)
        return {k: v for name, item in children for k, v in leaves(item, f"{path}/{name}").items()}
    return {} if data is None else {path: data}


def infer(obs: Row, proposal: Row, facts: Row) -> Row:
    """Build candidate values from observations alone. No reviewed profile is available."""
    wire = facts["wire"]
    shape = dict(facts["login"])
    identified = facts["storage"]
    controls = obs["offer"]
    if not set(proposal["fields"]) == set(proposal["columns"]) == set(controls["change"]):
        raise ValueError("Missing field selection")
    if set(proposal) != {"fields", "submit", "columns", "table"}:
        raise ValueError("Unexpected model settings")
    if proposal["table"] not in identified["tables"] or len(wire["refresh"]) > 1:
        raise ValueError("Ambiguous storage or refresh")
    labels = (
        {f["label"] for f in controls["fields"]}
        | set(controls["buttons"].values())
        | set(facts.get("extra_hints", []))
    )
    if shape.get("path") == facts["screen"]:
        shape.pop("path", None)
    generated: Row = dict(
        method=wire["method"],
        endpoint=wire["endpoint"],
        sample=identified["sample"],
        submit=controls["buttons"][proposal["submit"]],
        login=shape,
        labels=sorted(labels),
        reads=sorted(set(wire["reads"]) | set(identified.get("related_reads", []))),
        suppress=sorted(set(wire["suppress"])),
        tables=sorted(set(identified["tables"])),
        unchanged=sorted(set(obs["proof"]) - set(controls["change"])),
    )
    if wire["refresh"]:
        generated["refresh"] = wire["refresh"][0]
    if wire["assets"]:
        generated["assets"] = posixpath.commonpath(wire["assets"])
    return generated


def complete(inferred: Row, inputs: Row) -> SpaSetup:
    """Supply only the unresolved values. No silent overrides or extra permissions."""
    combined = dict(inferred)
    for key, value in inputs.items():
        if key not in combined:
            combined[key] = value
        elif key == "login" and not combined[key].keys() & value.keys():
            combined[key] = combined[key] | value
        elif isinstance(combined[key], list) and not set(combined[key]) & set(value):
            combined[key] = combined[key] + value
        else:
            raise ValueError("Conflicting configuration")
    return SpaSetup.model_validate_json(json.dumps(combined))


def gaps(candidate: Row, grant: SpaSetup) -> Row:
    """Check every candidate against the independently authorized local fixture."""
    ceiling = grant.model_dump(mode="json")
    inputs: Row = {}
    for key, expected in ceiling.items():
        if key not in candidate:
            if expected is not None:
                inputs[key] = expected
            continue
        actual = candidate[key]
        if key == "login":
            if any(k not in expected or expected[k] != v for k, v in actual.items()):
                raise ValueError("Review login fields")
            missing = {k: v for k, v in expected.items() if k not in actual and v is not None}
            if missing:
                inputs[key] = missing
        elif isinstance(expected, list):
            if not set(actual) <= set(expected) or len(expected) != len(set(expected)):
                raise ValueError("Observation exceeds reviewed list")
            more = sorted(set(expected) - set(actual))
            if more:
                inputs[key] = more
        elif actual != expected or type(actual) is not type(expected):
            raise ValueError("Observation exceeds reviewed boundary")
    return inputs


def generate(
    grant: SpaSetup, obs: Row, proposal: Row, facts: Row, live: bool
) -> tuple[SpaSetup, Row]:
    candidate = infer(obs, proposal, facts)
    inputs = gaps(candidate, grant)
    profile = rebuild(
        dict(format="edit-observations/1", observation=obs, selection=proposal, facts=facts), inputs
    )
    auto = set(leaves(candidate))
    assembled = profile.model_dump(mode="json")
    supplied = leaves(assembled)
    external = sorted(set(supplied) - auto)
    proposed = sorted(leaves(proposal))
    total = len(supplied) + len(proposed)
    model = len(proposed) if live else 0
    return profile, dict(
        denominator=total,
        model=model,
        observed=len(auto),
        external=len(external),
        scripted=len(proposed) - model,
        generated_percent=round(100 * (model + len(auto)) / total, 2),
        external_paths=external,
        observed_paths=sorted(auto),
        selection_paths=proposed,
    )


def rebuild(bundle: Row, inputs: Row) -> SpaSetup:
    """Compile a non-executable configuration from public observations and missing inputs."""
    if (
        set(bundle) != {"format", "observation", "facts", "selection"}
        or bundle["format"] != "edit-observations/1"
    ):
        raise ValueError("Unknown observation format")
    obs, proposal = bundle["observation"], bundle["selection"]
    inferred = infer(obs, proposal, bundle["facts"])
    if (
        set(proposal["fields"]) != set(inputs["changes"])
        or any(obs["proof"].get(k) != v for k, v in proposal["fields"].items())
        or len(set(proposal["fields"].values())) != len(proposal["fields"])
        or list(obs["offer"]["buttons"].values()).count(inferred["submit"]) != 1
    ):
        raise ValueError("Unverified selection")
    return complete(inferred, inputs)


def spa_config(observations: Path, inputs: Path, output: Path) -> None:
    """Reconstruct a local draft profile without a prior profile, model, browser or database."""
    try:
        bundle = read(observations.absolute())
        manual = read(inputs.absolute())
        profile = rebuild(bundle, manual).model_dump(mode="json")
        write(output.absolute(), profile)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise typer.BadParameter(
            "Review observations, missing inputs and unused output path"
        ) from None
    typer.echo(
        json.dumps(
            dict(
                status="DRAFT",
                profile_digest=sha(profile),
                observation_digest=sha(bundle),
                external_values=len(leaves(manual)),
                profile_values=len(leaves(profile)),
                writes=0,
                approved=False,
            )
        )
    )
