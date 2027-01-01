"""Project-local, bounded observe / choose / act / verify for native text records."""

import json
import re
import sqlite3
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import typer
from testos_contracts.browser_case import MAX_ID, BrowserRule, BrowserSite, TextForm
from testos_gui.browser_case import OfflinePage, interactive, perform, render
from testos_gui.site_forms import detail_matches, label_findings, linked_row
from testos_kernel.browser_case import evaluate

from . import browser_directed as directed
from .browser_choice import TOOLS, choose, settings
from .browser_site import Connection, connect, effect, profile
from .form_check import digest, emit, exchange, image
from .guided import Reads
from .local_fixture import Fixture
from .local_retest import read, write
from .local_verification import browser_pin
from .project_history import home
from .project_scan import fingerprint as sha
from .ui_vision import environment_model

Row = dict[str, Any]
Rows = dict[int, dict[str, str]]
VERSION = "browser-case/1"


def projection(copy: Fixture, rule: BrowserRule) -> Rows:
    return read_projection(copy, rule.table, rule.key, rule.fields)


def read_projection(copy: Fixture, table: str, primary: str, mapping: dict[str, str]) -> Rows:
    """Only the approved public projection leaves SQLite. No SQL provided by a page."""
    copy.check()
    fields = sorted(mapping)
    names = [primary, *(mapping[f] for f in fields)]
    with closing(sqlite3.connect(copy.work.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if not db.execute(
            "select 1 from sqlite_schema where type='table' and name=?", (table,)
        ).fetchone():
            raise ValueError("Expected public table")
        actual = {r[1] for r in db.execute(f'PRAGMA table_info("{table}")')}
        if not set(names) <= actual:
            raise ValueError("Unknown result columns")
        columns = ",".join(f'"{n}"' for n in names)
        result: Rows = {}
        for key, *values in db.execute(f'SELECT {columns} FROM "{table}" LIMIT 10001'):
            if (
                type(key) is not int
                or not 1 <= key <= MAX_ID
                or key in result
                or len(result) >= 10000
                or any(type(v) is not str or len(v) > 2048 for v in values)
            ):
                raise ValueError("Expected unique positive keys and short text")
            result[key] = dict(zip(fields, values, strict=True))
    return result


def baseline(rows: Rows) -> Row:
    return dict(count=len(rows), sha=sha(rows))


class Visit:
    def __init__(
        self, scope: Row, folder: Path, copy: Fixture, adapter: Path, events: Row, browser: Any
    ):
        self.scope, self.folder, self.copy, self.adapter, self.events = (
            scope,
            folder,
            copy,
            adapter,
            events,
        )
        self.rule = BrowserRule.model_validate(scope["rule"])
        self.connection: Connection | None = None
        self.tab = OfflinePage(browser, csrf=scope.get("site", {}).get("csrf"))
        self.rows = projection(copy, self.rule)
        events["before"] = baseline(self.rows)
        if events["before"] != scope["baseline"]:
            raise ValueError("Unexpected starting state")
        events["unchanged"] = True

    def request(self, path: str, body: bytes | None = None) -> Row:
        trail = self.events["requests"]
        limit = 12 if self.scope.get("site", {}).get("detail") else 10
        if len(trail) >= (4 if self.scope["mode"] == "survey" else limit) + len(self.rule.via):
            raise ValueError("Request budget exhausted")
        event = dict(method="GET" if body is None else "POST", route=sha(path))
        trail.append(event)
        before = image(self.copy)
        if self.connection and digest(self.adapter) != self.scope["adapter_sha"]:
            raise ValueError("Connection changed")
        reply = (
            self.connection.send(path, body)
            if self.connection
            else exchange(
                self.adapter, self.scope["adapter_sha"], self.copy.work, self.rule.role, path, body
            )
        )
        event["status"] = reply["status"]
        if body is None and before != image(self.copy):
            self.events["unchanged"] = False
            raise ValueError("Read changed data")
        return reply

    def load(self, path: str) -> None:
        follow = path != self.rule.entry
        if follow and not self.tab.can_follow(path):
            raise ValueError("Cannot safely follow the approved link")
        reply = self.request(path)
        if reply["status"] != 200 or reply["media"] != "text/html" or not reply["body"]:
            raise ValueError("Expected a page")
        self.tab.load(path, reply["body"], follow=follow)

    def verify_row(self, key: int, values: dict[str, str], removed: list[str]) -> bool:
        edit = self.rule.path("update", key)
        if not self.connection or not self.connection.spec.detail:
            return self.tab.verify(edit, values, removed)
        detail = self.connection.spec.detail.format(id=key)
        if any(old in self.tab.page.locator("body").inner_text() for old in removed):
            return False
        columns = {self.rule.fields[k]: v for k, v in values.items()}
        readback = self.scope.get("readback")
        listing = readback["listing"] if readback else self.connection.spec.listing
        if not linked_row(self.tab, edit, detail, [columns[c] for c in listing]):
            return False
        reply = self.request(detail)
        if reply["status"] != 200 or reply["media"] != "text/html" or not reply["body"]:
            raise ValueError("Missing approved detail page")
        view = OfflinePage(self.tab.context.browser)
        try:
            view.load(detail, reply["body"])
            return detail_matches(view, columns, removed, readback["layout"] if readback else None)
        finally:
            view.context.close()

    def check_labels(self, op: str, shape: TextForm) -> None:
        if self.connection:
            actual = sorted(label_findings(self.tab, shape, self.connection.axe))
            self.events.setdefault("labels", {})[op] = actual
            if actual != self.scope["fill"]["findings"][op]:
                raise ValueError("Changed label evidence")
            if self.connection.spec.require_labels:
                captions = self.scope["fill"]["captions"][op]
                page = self.tab.page
                form = page.locator("form").nth(shape.index)
                self.events.setdefault("names", {})[op] = all(
                    form.locator(f'{c.tag}[name="{c.name}"]')
                    .and_(page.get_by_role("textbox", name=captions[c.name], exact=True))
                    .count()
                    == 1
                    for c in shape.controls
                )

    def survey(self, model: Row | None) -> None:
        rule = self.rule
        forms: dict[str, TextForm] = {}
        paths = {"A": rule.create, "B": rule.path("update", rule.sample)}

        def inspect(key: str) -> Row:
            op = "create" if key == "A" else "update"
            if key == "A" and rule.via:
                visited: list[str] = []
                while not self.tab.can_follow(rule.create):
                    links = [
                        path
                        for path in rule.via
                        if path not in visited and self.tab.can_follow(path)
                    ]
                    if len(links) != 1:
                        raise ValueError("Ambiguous or missing intermediate link")
                    self.load(links[0])
                    visited.append(links[0])
                self.events["via"] = visited
            self.load(paths[key])
            current = {} if key == "A" else self.rows[rule.sample]
            shape = self.tab.inspect(paths[key], paths[key], current)
            self.check_labels(op, shape)
            shape.values(rule, op)
            forms[op] = shape
            if key == "B" and rule.delete:
                delete = self.tab.inspect(paths[key], rule.path("delete", rule.sample), {})
                delete.values(rule, "delete")
                forms["delete"] = delete
            return dict(tags=[c.tag for c in shape.controls], shape=sha(shape.model_dump()))

        reads = Reads(
            self.folder, {TOOLS["A"]: lambda: inspect("A"), TOOLS["B"]: lambda: inspect("B")}
        )
        seen: dict[str, list[str]] = {}
        self.events["audit_id"] = reads.id
        for _ in range(2):
            self.load(rule.entry)
            offered = [
                k
                for k, p in paths.items()
                if k not in seen
                and (
                    self.tab.can_follow(p)
                    or (k == "A" and any(self.tab.can_follow(x) for x in rule.via))
                )
            ]
            action = choose(offered, seen, model, self.events["decisions"])
            result = reads.read(TOOLS[action])
            seen[action] = result["tags"]
        if set(forms) != set(rule.operations()):
            raise ValueError("Incomplete discovery")
        samples = [v for op, shape in forms.items() for v in shape.values(rule, op).values()]
        if len(set(samples)) != len(samples) or any(
            v in samples for row in self.rows.values() for v in row.values()
        ):
            raise ValueError("Samples collide")
        self.events["forms"] = {k: v.model_dump() for k, v in forms.items()}
        source = render(rule, forms, self.scope.get("fill", {}).get("order"))
        with (self.folder / "steps.py").open("x", encoding="utf8", newline="\n") as output:
            output.write(source)
        self.events["script"] = digest(self.folder / "steps.py")

    def run(self, model: Row | None = None) -> None:
        rule = self.rule
        proposed = directed.samples(self.scope) if "assisted" in self.scope else None
        if proposed:
            values_in_use = {v for row in self.rows.values() for v in row.values()}
            if any(v in values_in_use for batch in proposed.values() for v in batch.values()):
                raise directed.DecisionError("sample_collision")
        key = 0
        current: dict[str, str] = {}
        self.load(rule.entry)
        if not self.verify_row(rule.sample, self.rows[rule.sample], []):
            self.events["gaps"].append("reference_readback_mismatch")
            return
        for op in list(proposed) if proposed else rule.operations():
            page = rule.path("create" if op == "create" else "update", key)
            action = rule.path(op, key)
            if op == "create":
                for path in self.scope.get("via", []):
                    self.load(path)
            self.load(page)
            shape = self.tab.inspect(page, action, {} if op == "delete" else current)
            expected = TextForm.model_validate(self.scope["forms"][op])
            if shape != expected:
                self.events["drift"] = dict(
                    operation=op,
                    before=sha(expected.model_dump()),
                    observed=sha(shape.model_dump()),
                    previous_index=expected.index,
                    observed_index=shape.index,
                    repair="review_layout"
                    if shape.controls == expected.controls and shape.submitter == expected.submitter
                    else "review_fields",
                )
                raise ValueError("Control drift")
            values = proposed[op] if proposed else expected.values(rule, op)
            self.check_labels(op, shape)
            if self.connection:
                body, filled = self.tab.ordered(
                    action, shape, values, self.scope["fill"]["order"][op]
                )
            elif proposed:
                if not model:
                    raise directed.DecisionError("missing_model")
                from functools import partial

                decision = partial(directed.decide, self.scope, self.events, model, op)
                body = self.tab.capture(
                    action, shape, values, partial(interactive, decide=decision)
                )
            else:
                body = self.tab.capture(action, shape, values, perform)
            step: Row = dict(operation=op, form=sha(shape.model_dump()), body=sha(values))
            if self.connection:
                step["filled"] = filled
            self.events["steps"].append(step)
            reply = self.request(action, body)
            step["status"] = reply["status"]
            after = projection(self.copy, rule)
            step["count"] = len(after)
            if op == "create":
                fresh = set(after) - set(self.rows)
                if len(fresh) != 1:
                    self.events["gaps"].append("no_unique_new_record")
                    return
                key = fresh.pop()
            step.update(
                id=key,
                others=sha({i: v for i, v in after.items() if i != key}),
                target=sha(after.get(key)),
            )
            # Never follow a response Location. Re-open the agreed listing independently.
            self.load(rule.entry)
            if not self.verify_row(rule.sample, self.rows[rule.sample], []):
                self.events["gaps"].append("missing_reference_row")
                return
            step["ui"] = self.verify_row(key, values, list(current.values()))
            checks = evaluate(self.scope, self.events)["checks"]
            if checks["request_trace"] != "PASS" or any(
                v != "PASS" for k, v in checks.items() if k.startswith(op + ".")
            ):
                self.events["gaps"].append("effect_mismatch")
                return
            current = values


def store(root: Path, rid: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{32}", rid):
        raise ValueError("Invalid record ID")
    folder = home(root) / "browser-cases" / rid
    if folder.resolve() != folder:
        raise ValueError("Invalid storage path")
    return folder


def setup_forms(root: Path, scope: Row) -> Row:
    from .browser_setup import fill_plan, opened

    draft = opened(root, scope["setup_ref"])
    req, obs = draft["request"], draft["observed"]
    if (
        any(scope[k] != req[k] for k in ("fixture", "browser", "adapter", "adapter_sha", "python"))
        or scope["baseline"] != obs["baseline"]
        or scope["rule"] != obs["rule"]
        or scope.get("site") != req.get("site")
        or scope.get("readback") != obs.get("readback")
        or scope.get("label_engine") != req.get("label_engine")
        or "site" in req
        and scope["fill"]
        != fill_plan(
            obs, scope["selection"], require_labels=req["site"].get("require_labels", False)
        )
    ):
        raise ValueError("Repeat discovery after changing the reviewed environment or rule")
    return dict(obs["forms"])


def read_case(root: Path, ref: str) -> Row:
    rid, _, pin = ref.partition(":")
    folder = store(root, rid)
    item = read(folder / "report.json")
    scope = item["scope"]
    evidence = item["evidence"]
    if (
        sha(item) != pin
        or item["id"] != rid
        or scope["format"] != VERSION
        or scope["project"] != sha(str(root.resolve()))
        or read(folder / "approved.json") != dict(id=rid, scope=scope)
    ):
        raise ValueError("Unverified browser case")
    if scope["mode"] not in ("survey", "run"):
        raise ValueError("Invalid browser case")
    if scope["mode"] == "survey" and item["status"] == "READY":
        rule = BrowserRule.model_validate(scope["rule"])
        forms = {k: TextForm.model_validate(v) for k, v in evidence["forms"].items()}
        if (
            evidence["gaps"]
            or evidence["recovery"] != "UNCHANGED"
            or not evidence["unchanged"]
            or evidence["before"] != scope["baseline"]
            or set(forms) != set(rule.operations())
            or digest(folder / "steps.py") != evidence["script"]
            or (folder / "steps.py").read_bytes()
            != render(rule, forms, scope.get("fill", {}).get("order")).encode()
            or audit_hash(folder, evidence) != evidence["audit"]
            or not survey_trail(rule, evidence)
            or ("setup_ref" in scope and setup_forms(root, scope) != evidence["forms"])
            or "site" in scope
            and (
                not BrowserSite.model_validate(scope["site"]).session_ok(evidence)
                or evidence.get("labels") != scope["fill"]["findings"]
            )
        ):
            raise ValueError("Incomplete observation or changed code")
    elif scope["mode"] == "run":
        source = read_case_source(root, scope["source"])
        original = run_scope(source, scope["source"], scope["parent"])
        if "assisted" in scope:
            original = directed.bind(original, scope["assisted"])
            directed.verify_decisions(scope, evidence)
        result = evaluate(scope, evidence)
        if scope != original or item["result"] != result or item["status"] != result["gate"]:
            raise ValueError("Evidence does not support the stored result")
    return item


def survey_trail(rule: BrowserRule, events: Row) -> bool:
    decisions = events["decisions"]
    if len(decisions) != 2 or {x["decision"] for x in decisions} != set(TOOLS):
        return False
    seen: dict[str, list[str]] = {}
    via = events.get("via", [])
    if len(set(via)) != len(via) or not set(via) <= set(rule.via):
        return False
    order = []
    for row in decisions:
        action = row["decision"]
        offered = [key for key in TOOLS if key not in seen]
        if row["offered"] != offered or row["observation"] != sha(
            dict(available=offered, observed=seen)
        ):
            return False
        op = "create" if action == "A" else "update"
        seen[action] = [f["tag"] for f in events["forms"][op]["controls"]]
        order.append(rule.entry)
        if action == "A":
            order.extend(via)
        order.append(rule.path(op, rule.sample))
    return bool(
        events["requests"] == [dict(method="GET", route=sha(path), status=200) for path in order]
    )


def audit_hash(folder: Path, events: Row) -> str:
    key = events["audit_id"]
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Invalid audit")
    directory = folder / "agent-audit" / key
    items = [read(p) for p in sorted(directory.glob("*.json"))]
    if len(items) != 2 or any(
        not x["audit"] or x["record"]["status"] != "SUCCEEDED" for x in items
    ):
        raise ValueError("Missing tool records")
    return sha(items)


def read_case_source(root: Path, ref: str) -> Row:
    folder = store(root, ref.partition(":")[0])
    if read(folder / "approved.json")["scope"]["mode"] != "survey":
        raise ValueError("Expected a survey")
    row = read_case(root, ref)
    if row["status"] != "READY":
        raise ValueError("Incomplete survey")
    return row


def run_scope(item: Row, source: str, parent: str) -> Row:
    obs = item["evidence"]
    via = obs.get("via", [])
    rule = BrowserRule.model_validate(item["scope"]["rule"])
    if len(set(via)) != len(via) or not set(via) <= set(rule.via):
        raise ValueError("Unapproved intermediate route")
    return dict(
        item["scope"],
        **({"via": via} if via else {}),
        mode="run",
        source=source,
        parent=parent,
        forms=obs["forms"],
        script=obs["script"],
        model=settings(None),
    )


def execute(root: Path, scope: Row, approval: str, model: Row | None = None) -> Row:
    root = root.resolve(strict=True)
    rule = BrowserRule.model_validate(scope["rule"])
    fixture = Fixture(root, scope["fixture"]["id"])
    adapter = root / scope["adapter"]
    survey = scope["mode"] == "survey"
    assisted = scope.get("assisted")
    if assisted and (
        survey
        or not model
        or sha(settings(model)) != assisted["request"]["model"]
        or assisted["prompt"] != sha(directed.ACT)
    ):
        raise ValueError("Review the model or changed decision instructions")
    if (
        adapter.parent != root
        or adapter.suffix not in (".py", ".json")
        or adapter.stat().st_size > 256000
        or digest(adapter) != scope["adapter_sha"]
        or fixture.binding != scope["fixture"]
        or (not assisted and settings(model) != scope["model"])
        or scope["python"] != sys.version
    ):
        raise ValueError("Review adapter, copy and runtime again")
    checked_profile = profile(adapter, scope["adapter_sha"], scope["fixture"]["id"], rule.role)
    if checked_profile != {k: scope[k] for k in ("site", "label_engine") if k in scope}:
        raise ValueError("Changed local site")
    if checked_profile:
        if assisted or "setup_ref" not in scope:
            raise ValueError("Local sites require a fixed, independently checked setup")
        BrowserSite.model_validate(scope["site"]).validate_rule(rule)
    with fixture.exclusive():
        if not fixture.matches() or fixture.pending.exists():
            raise ValueError("Finish fixture recovery")
        rows = projection(fixture, rule)
        if rule.sample not in rows:
            raise ValueError("Missing synthetic sample for inspection")
        if survey:
            scope["baseline"] = baseline(rows)
        bound = setup_forms(root, scope) if survey and "setup_ref" in scope else None
        engine, exe = browser_pin()
        if engine != scope["browser"] or scope["baseline"] != baseline(rows):
            raise ValueError("Review a new baseline")
        rid = approval.partition(".")[0] if approval else uuid4().hex
        folder = store(root, rid)
        approved = dict(id=rid, scope=scope)
        grant = rid + "." + sha(approved)
        if not approval:
            return dict(
                status="PREVIEW",
                scope=scope,
                approve=grant,
                writes=[]
                if survey
                else list(directed.samples(scope))
                if assisted
                else rule.operations(),
                **(
                    dict(
                        model=settings(model)["model"],
                        destination=directed.destination(model),
                        max_calls=assisted["limit"],
                    )
                    if assisted and model
                    else {}
                ),
                execution="NOT_RUN",
                effect=(
                    effect(scope["site"])
                    if checked_profile
                    else "Adapter runs as your OS user. Only the SQLite copy is restored. "
                    "Use a disposable application with no external effects. JavaScript is off. "
                )
                + (
                    f"Up to {4 + len(rule.via)} page GETs. No business submissions."
                    if survey
                    else "Only synthetic data on the new row. Send anonymous field constraints and "
                    "verification states for live fill and submit decisions. No deletion."
                    if assisted
                    else "Create once, then edit only that row. Recheck approved result pages."
                    if checked_profile
                    else "One POST per operation. Edit and delete apply only to the new row."
                ),
            )
        if approval != grant:
            raise ValueError("Approval mismatch")
        folder.mkdir(parents=True, exist_ok=False)
        write(folder / "approved.json", approved)
        events: Row = dict(steps=[], requests=[], decisions=[], gaps=[], recovery="NOT_RUN")
        started = time.monotonic()
        record: Row = dict(approved, started=datetime.now(UTC).isoformat(), evidence=events)
        fixture.begin(rid)
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=exe)
                with closing(browser), connect(scope, fixture, browser, events) as connection:
                    agent = Visit(scope, folder, fixture, adapter, events, browser)
                    agent.connection = connection
                    if survey:
                        agent.survey(model)
                        events["audit"] = audit_hash(folder, events)
                        if bound is not None and bound != events["forms"]:
                            events["gaps"].append("repeat_setup_after_form_change")
                        if scope.get("repair_for"):
                            original = read_case(root, scope["repair_for"])["scope"]
                            delta = []
                            for op, form in events["forms"].items():
                                old = original["forms"][op]
                                if dict(old, index=form["index"]) != form or original.get(
                                    "via", []
                                ) != events.get("via", []):
                                    events["gaps"].append("repair_requires_new_rule")
                                    break
                                if old["index"] != form["index"]:
                                    delta.append(
                                        dict(operation=op, old=old["index"], new=form["index"])
                                    )
                            if not delta:
                                events["gaps"].append("no_layout_change")
                            events["proposed_positions"] = delta
                    else:
                        agent.run(model)
        except directed.DecisionError as exc:
            events["gaps"].append(str(exc))
        except (Exception, KeyboardInterrupt):
            events["gaps"].append(
                "control_changed"
                if "drift" in events
                else "unexpected_read_effect"
                if events.get("unchanged") is False
                else "decision_stopped"
                if any(d["decision"] == "stop" for d in events["decisions"])
                else "inspection_interrupted"
            )
        finally:
            try:
                events["recovery"] = fixture.restore()
            except (Exception, KeyboardInterrupt):
                events["recovery"] = "FAILED"
                events["gaps"].append("fixture_recovery_required")
            if survey:
                ready = (
                    not events["gaps"] and events["recovery"] == "UNCHANGED" and "audit" in events
                )
                record.update(status="READY" if ready else "INCOMPLETE", execution="NOT_RUN")
            else:
                if assisted:
                    directed.verify_decisions(scope, events)
                result = evaluate(scope, events)
                record.update(status=result["gate"], result=result)
            record["duration_ms"] = int(1000 * (time.monotonic() - started))
            write(folder / "report.json", record)
        ref = rid + ":" + sha(record)
        write(folder / "receipt.json", dict(ref=ref))
        return dict(record, ref=ref)


def survey(
    root: Path,
    fixture: str,
    adapter: str,
    rule: BrowserRule,
    approve: str = "",
    model: Row | None = None,
    *,
    setup_ref: str = "",
    selection: Row | None = None,
) -> Row:
    root = root.resolve(strict=True)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}\.(py|json)", adapter):
        raise ValueError("Use a project-root adapter or JSON connection profile")
    scope: Row = dict(
        format=VERSION,
        mode="survey",
        project=sha(str(root)),
        rule=rule.model_dump(),
        fixture=Fixture(root, fixture).binding,
        adapter=adapter,
        adapter_sha=digest(root / adapter),
        python=sys.version,
        browser=browser_pin()[0],
        model=settings(model),
    )
    if setup_ref:
        scope["setup_ref"] = setup_ref
    if adapter.endswith(".json"):
        from .browser_setup import fill_plan, opened

        if not setup_ref or not selection:
            raise ValueError("Use browser-setup to review a local site")
        obs = opened(root, setup_ref)["observed"]
        site_profile = profile(root / adapter, scope["adapter_sha"], fixture, rule.role)
        scope.update(
            **site_profile,
            **({"readback": obs["readback"]} if "readback" in obs else {}),
            selection=selection,
            fill=fill_plan(obs, selection, require_labels=site_profile["site"]["require_labels"]),
        )
    return execute(root, scope, approve, model)


def replay(root: Path, source: str, approve: str = "", parent: str = "") -> Row:
    item = read_case_source(root, source)
    if item["scope"].get("repair_for"):
        if parent and parent != item["scope"]["repair_for"]:
            raise ValueError("Cannot replace the original")
        parent = item["scope"]["repair_for"]
    scope = run_scope(item, source, parent)
    if parent:
        before = read_case(root, parent)
        keys = ("project", "rule", "fixture", "baseline", "adapter", "browser", "python")
        if (
            before["scope"]["mode"] != "run"
            or "assisted" in before["scope"]
            or any(
                before["scope"].get(k) != scope.get(k)
                for k in ("site", "label_engine", "fill", "readback")
            )
            or before["scope"].get("via", []) != scope.get("via", [])
            or any(before["scope"][k] != scope[k] for k in keys)
        ):
            raise ValueError("Keep the original environment and oracle")
        # A layout-only repair may change positions, never controls or test data.
        if any(
            TextForm.model_validate(shape).model_dump(exclude={"index"})
            != TextForm.model_validate(before["scope"]["forms"][op]).model_dump(exclude={"index"})
            for op, shape in scope["forms"].items()
        ):
            raise ValueError("Different controls require separate evaluation")
    return execute(root, scope, approve)


def assisted_run(root: Path, ref: str, model: Row, approve: str = "") -> Row:
    record = directed.opened(root, ref)
    source = record["request"]["source"]
    item = read_case_source(root, source)
    scope = directed.bind(run_scope(item, source, ""), record)
    return execute(root, scope, approve, model)


def emit_browser(row: Row) -> None:
    emit(row)
    if row.get("status") == "INCOMPLETE":
        raise typer.Exit(2)


def browser_survey(
    fixture: str,
    adapter: str,
    source: str,
    role: str,
    entry: str,
    create: str,
    edit: str,
    sample: int,
    table: str,
    key: str,
    field: list[str] = typer.Option(...),
    via: list[str] = typer.Option([]),
    delete: str | None = None,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = "",
    model: bool = False,
) -> None:
    """Review routes and column mappings, then inspect without submitting."""
    try:
        pairs = dict(x.split("=", 1) for x in field)
        if len(pairs) != len(field):
            raise ValueError("Repeated fields")
        rule = BrowserRule(
            source=source,
            role=role,
            entry=entry,
            create=create,
            edit=edit,
            delete=delete,
            via=via,
            sample=sample,
            table=table,
            key=key,
            fields=pairs,
        )
        row = survey(
            project, fixture, adapter, rule, approve, environment_model() if model else None
        )
    except Exception:
        raise typer.BadParameter(
            "Check the reviewed public routes, field=column bindings and local copy"
        ) from None
    emit_browser(row)


def browser_run(
    source: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = "",
    parent: str = "",
) -> None:
    """Preview, then approve a single replay. Use --parent to preserve the comparison."""
    try:
        if source.startswith("text:"):
            if parent:
                raise ValueError("Model drafts cannot replace an earlier case")
            row = assisted_run(project, source, environment_model(), approve)
        else:
            row = replay(project, source, approve, parent)
    except Exception:
        raise typer.BadParameter(
            "Review the survey, runtime, approval, prior record and recovery"
        ) from None
    emit_browser(row)


def browser_plan(
    source: str,
    goal: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = "",
) -> None:
    """Preview anonymous model input, then request a draft. This never submits a form."""
    try:
        row = directed.propose(project, source, goal, environment_model(), approve)
    except (ValueError, OSError, KeyError):
        raise typer.BadParameter("Review the survey, model and one-use approval") from None
    emit_browser(row)
    if row["status"] == "STOPPED":
        raise typer.Exit(2)


def browser_result(
    ref: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    export: Path | None = None,
) -> None:
    """Verify a survey or result and optionally export the reviewed Playwright steps."""
    try:
        item = read_case(project, ref)
        if export:
            if "assisted" in item["scope"]:
                raise ValueError("A live decision trace cannot be exported as fixed steps")
            src = item["scope"].get("source", ref)
            seen = read_case_source(project, src)
            forms = {k: TextForm.model_validate(v) for k, v in seen["evidence"]["forms"].items()}
            with export.open("x", encoding="utf8", newline="\n") as output:
                output.write(
                    render(
                        BrowserRule.model_validate(seen["scope"]["rule"]),
                        forms,
                        seen["scope"].get("fill", {}).get("order"),
                    )
                )
        parent = item["scope"].get("parent")
        if parent:
            old = read_case(project, parent)
            item["comparison"] = dict(
                before=old["status"],
                after=item["status"],
                changed_checks=[
                    k
                    for k, v in item["result"]["checks"].items()
                    if old["result"]["checks"].get(k) != v
                ],
                plan_changed=item["scope"]["script"] != old["scope"]["script"],
            )
    except Exception:
        raise typer.BadParameter(
            "Missing or changed evidence, or export destination occupied"
        ) from None
    emit_browser(item)


def history(root: Path) -> Row:
    """Non-authoritative local index. Approval always reloads the referenced case."""
    base = home(root) / "browser-cases"
    if base.resolve() != base:
        raise ValueError("Unexpected archive")
    rows = []
    invalid = 0
    for path in base.glob("*/receipt.json"):
        try:
            ref = read(path)["ref"]
            if ref.partition(":")[0] != path.parent.name:
                raise ValueError("Unexpected receipt")
            item = read_case(root, ref)
            scope = item["scope"]
            rows.append(
                dict(
                    ref=ref,
                    time=item["started"],
                    kind=scope["mode"],
                    status=item["status"],
                    source=scope.get("source"),
                    parent=scope.get("parent"),
                    **({"repair_for": scope["repair_for"]} if scope.get("repair_for") else {}),
                    rule=sha(scope["rule"]),
                    recovery=item["evidence"]["recovery"],
                )
            )
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            invalid += 1
    return dict(items=sorted(rows, key=lambda x: x["time"], reverse=True), invalid=invalid)


def repair(root: Path, ref: str, approve: str = "") -> Row:
    """Use the original public rule. A draft has no execution authority."""
    original = read_case(root, ref)
    old = original["scope"]
    if (
        old["mode"] != "run"
        or "assisted" in old
        or original["status"] != "INCONCLUSIVE"
        or original["evidence"].get("drift", {}).get("repair") != "review_layout"
    ):
        raise ValueError("Only reviewed layout drift supports this repair")
    source = read_case_source(root, old["source"])
    scope = dict(
        source["scope"],
        model=settings(None),
        repair_for=ref,
        adapter_sha=digest(root.resolve() / old["adapter"]),
    )
    scope.pop("baseline")
    # A separately approved repair compares the new layout with the original case.
    scope.pop("setup_ref", None)
    return execute(root, scope, approve)


def browser_repair(
    ref: str,
    project: Path = typer.Option(Path("."), exists=True, file_okay=False),
    approve: str = "",
) -> None:
    """Review new form positions. Never submit, change the rule or overwrite a failure."""
    try:
        result = repair(project, ref, approve)
    except Exception:
        raise typer.BadParameter(
            "Check the original layout drift, code and approved fixture"
        ) from None
    emit_browser(result)


def browser_history(project: Path = typer.Option(Path("."), exists=True, file_okay=False)) -> None:
    """Find reusable surveys, failures and replays in this project."""
    typer.echo(json.dumps(history(project), indent=2))
