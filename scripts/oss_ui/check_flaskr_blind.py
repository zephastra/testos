"""Blind, bounded Flaskr trial. The agent sees no source until a recorded BLOCK."""

import asyncio
import hashlib
import os
import runpy
import secrets
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from mcp.server.fastmcp import FastMCP
from playwright.sync_api import sync_playwright
from testos_cli.browser_binding import bind_controls
from testos_cli.browser_case import read_case, replay, survey
from testos_cli.form_check import digest, exchange, image
from testos_cli.local_fixture import Fixture
from testos_cli.local_retest import read, write
from testos_cli.local_verification import browser_pin
from testos_cli.project_scan import fingerprint as sha
from testos_cli.ui_agent_policy import Slots, check_slot
from testos_contracts.browser_case import TextForm
from testos_gui.browser_case import OfflinePage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_flaskr_repair import SCOPE, configure, report, restored, tree  # noqa: E402
from flaskr_agent import VERSION, prepare_fixture, target  # noqa: E402
from flaskr_worktree import FAULTS, Edit, install, repository, revision, staged  # noqa: E402

PROMPT = """Check a disposable public Flaskr tutorial. Creating a post and editing the
new post must each persist the submitted text and show it in full on the listing.
Use only testos MCP tools, sequentially. First inspect_forms, then infer a column for
each anonymous control on each page and use try_control once. Stop if ambiguous.
On PASS, stop. Only on BLOCK, inspect the repository using read_sources as needed,
diagnose the cause from evidence, and stage your own minimal fix with stage_patch.
Immediately call retest with the returned ticket once. It waits for local code review.
Never change tests, expectations, privileges or cleanup. Stop on rejection.
Summarize the observations and the result. Do not use shell commands or other tools."""
TOOLS = ["inspect_forms", "try_control", "read_sources", "stage_patch", "retest"]


def sample(root):
    # Public projection and role are operator decisions. No HTML names or positions here.
    with closing(sqlite3.connect((root / "seed.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return dict(
            db.execute("SELECT body,title FROM post WHERE id=?", (target()["sample"],)).fetchone()
        )


def discover(root, key, adapter):
    copy = Fixture(root, key)
    scope = target()
    engine, exe = browser_pin()
    observed = dict(browser=engine, forms={}, controls={}, prior={}, public={})
    with copy.exclusive():
        copy.begin(uuid4().hex)
        before = image(copy)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=exe)
                tab = OfflinePage(browser)
                for op in SCOPE:
                    path = (
                        scope["create"]
                        if op == "create"
                        else scope["edit"].format(id=scope["sample"])
                    )
                    for url in (scope["entry"], path):
                        res = exchange(root / "harness.py", adapter, copy.work, scope["role"], url)
                        assert res["status"] == 200 and res["media"] == "text/html"
                        assert image(copy) == before
                        tab.load(url, res["body"], follow=url == path)
                    # Read existing values only locally. Never show the model names or values.
                    prior = {}
                    if op == "update":
                        prior = tab.page.evaluate("""() => Object.fromEntries(
                            [...document.forms].filter(f=>f.action===location.href)
                            .flatMap(f=>[...f.elements].filter(e=>e.name).map(e=>[e.name,e.value]))
                        )""")
                    shape = tab.inspect(path, path, prior)
                    observed["forms"][op] = shape.model_dump()
                    form = tab.page.locator("form").nth(shape.index)
                    names, public = {}, []
                    for field in shape.controls:
                        code = secrets.token_hex(4)
                        names[code] = field.name
                        el = form.locator(f'{field.tag}[name="{field.name}"]')
                        label = el.evaluate("e=>e.labels.length===1 ? e.labels[0].innerText : ''")
                        assert label in {"Title", "Body"}  # Reviewed for external disclosure only.
                        public.append(
                            dict(id=code, label=label, tag=field.tag, required=field.shape.required)
                        )
                    if op == "update":
                        observed["prior"] = {name: sha(value) for name, value in prior.items()}
                    secrets.SystemRandom().shuffle(public)
                    observed["public"][op] = public
                    observed["controls"][op] = names
                browser.close()
        finally:
            recovery = copy.restore()
        assert recovery == "UNCHANGED" and copy.matches()
    return observed


def resolve(root, observed, assignments):
    return bind_controls(
        target(),
        {k: TextForm.model_validate(v) for k, v in observed["forms"].items()},
        observed["controls"],
        assignments,
        observed["prior"],
        sample(root),
    )


def begin(root, case, live):
    _, key, adapter = prepare_fixture(root)
    base, files = repository(root, "clean"), repository(root, case)
    assert revision(base) == tree(root)
    install(root, base, files)
    assert tree(root) == revision(files)
    pin = digest(root / adapter)
    session = dict(
        case=case,
        version=VERSION,
        live=live,
        fixture=key,
        adapter=pin,
        observed=discover(root, key, pin),
        revision=revision(files),
        browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
    )
    assert restored(root, session)
    write(root / "blind.json", session)
    return sha(session)


def create_plan(root, session, assignments):
    rule = resolve(root, session["observed"], assignments)
    assert tree(root) == session["revision"] and restored(root, session)
    assert digest(root / "harness.py") == session["adapter"]
    args = root, session["fixture"], "harness.py", rule
    preview = survey(*args)
    assert preview["writes"] == []
    source = survey(*args, preview["approve"])
    assert source["status"] == "READY" and source["evidence"]["recovery"] == "UNCHANGED"
    view = replay(root, source["ref"])
    assert view["writes"] == SCOPE and view["scope"]["forms"] == session["observed"]["forms"]
    assert view["scope"]["browser"] == session["observed"]["browser"]
    cfg = dict(
        session=sha(session),
        assignments=assignments,
        fixture=session["fixture"],
        first=view["approve"],
        source=source["ref"],
        scope=view["scope"],
    )
    write(root / "plan.json", cfg)
    return cfg


def result(row, files):
    evidence = row["evidence"]
    reply = dict(
        gate=row["status"],
        checks=row["result"]["checks"],
        submitted=[s["operation"] for s in evidence["steps"]],
        recovery=evidence["recovery"],
    )
    if row["status"] == "BLOCK" and not row["scope"]["parent"]:
        reply["files"] = sorted(files)
    return reply


def decision(index, parent, current):
    return dict(index=index, parent=parent, revision=sha(current))


def proposal(files, parent, edits, reads):
    candidate = staged(files, edits, {p for group in reads for p in group})
    data = dict(
        parent=parent,
        before=revision(files),
        after=revision(candidate),
        edits=[e.model_dump() for e in edits],
        reads=reads,
    )
    return data, candidate


def approve(root, ticket):
    change = read(root / "proposal.json")
    assert sha(change) == ticket and change["parent"] == read(root / "run1.json")["ref"]
    assert tree(root) == change["before"]
    write(root / "review.json", dict(ticket=ticket))


class Trial:
    def __init__(self, root, pin):
        self.root = root
        self.session = read(root / "blind.json")
        assert sha(self.session) == pin
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = self.session["browsers"]
        self.files = repository(root, self.session["case"])
        assert revision(self.files) == tree(root) == self.session["revision"]
        self.state = "start"
        self.reads = []

    def inspect(self):
        assert self.state == "start"
        self.state = "observed"
        return dict(forms=self.session["observed"]["public"], columns=sorted(sample(self.root)))

    def run(self, index, parent, current):
        item = self.slots.run(
            index,
            decision(index, parent, current),
            lambda: report(
                self.root, self.cfg, parent, current, self.cfg["first"] if index == 1 else ""
            ),
        )
        write(self.root / f"run{index}.json", item)
        return read_case(self.root, item["ref"]), item["ref"]

    def submit(self, assignments):
        assert self.state == "observed"
        self.state = "closed"
        self.cfg = create_plan(self.root, self.session, assignments)
        self.slots = Slots(self.root, sha(self.cfg), 2)
        row, self.parent = self.run(1, "", self.session["revision"])
        if row["status"] == "BLOCK":
            self.state = "blocked"
        return result(row, self.files)

    def sources(self, paths):
        assert self.state == "blocked" and len(self.reads) < 10
        assert paths and len(paths) == len(set(paths)) and set(paths) <= self.files.keys()
        self.reads.append(paths)
        return dict(sources={p: self.files[p] for p in paths})

    def stage(self, edits):
        assert self.state == "blocked"
        self.state = "closed"
        data, self.candidate = proposal(self.files, self.parent, edits, self.reads)
        self.ticket = sha(data)
        write(self.root / "proposal.json", data)
        # The unmodified, pinned package has already been reviewed for local execution.
        # Never substitute those bytes for an edit. Other trees require a local reviewer.
        if self.candidate == repository(self.root, "clean"):
            write(self.root / "review.json", dict(ticket=self.ticket, basis="pinned-package"))
        self.state = "staged"
        return dict(ticket=self.ticket, staged=True)

    def retest(self, ticket):
        assert self.state == "staged" and ticket == self.ticket
        self.state = "closed"
        until = monotonic() + 75
        while not (self.root / "review.json").exists() and monotonic() < until:
            sleep(0.4)
        review = read(self.root / "review.json")
        assert review == dict(ticket=ticket) or (
            review == dict(ticket=ticket, basis="pinned-package")
            and self.candidate == repository(self.root, "clean")
        )
        assert sha(read(self.root / "proposal.json")) == ticket
        assert tree(self.root) == self.session["revision"] and restored(self.root, self.session)
        assert sha(self.cfg) == sha(read(self.root / "plan.json"))
        install(self.root, self.files, self.candidate)
        row, _ = self.run(2, self.parent, revision(self.candidate))
        return result(row, self.files)


def serve(root, pin):
    serve_trial(Trial(root, pin))


def serve_trial(trial):
    server = FastMCP("TestOS")
    lock = asyncio.Lock()

    async def invoke(fn, *args):
        async with lock:
            try:
                return await asyncio.to_thread(fn, *args)
            except Exception as exc:
                trial.state = "closed"
                return dict(status="REJECTED", category=type(exc).__name__)

    @server.tool()
    async def inspect_forms() -> dict:
        """Read two public form descriptions and the approved result column names."""
        return await invoke(trial.inspect)

    @server.tool()
    async def try_control(assignments: dict[str, str]) -> dict:
        """Map every anonymous id to a column. TestOS will fill, submit, verify and restore."""
        return await invoke(trial.submit, assignments)

    @server.tool()
    async def read_sources(paths: list[str]) -> dict:
        """After BLOCK read one or more listed files. At most ten sequential reads."""
        return await invoke(trial.sources, paths)

    @server.tool()
    async def stage_patch(edits: list[Edit]) -> dict:
        """Propose 1-16 unique exact text replacements across inspected application files."""
        return await invoke(trial.stage, edits)

    @server.tool()
    async def retest(ticket: str) -> dict:
        """Wait for independent review, apply your exact edits and rerun the same plan once."""
        return await invoke(trial.retest, ticket)

    server.run(transport="stdio")


def verify(root):
    configure(root)
    session = read(root / "blind.json")
    cfg = read(root / "plan.json")
    assert cfg["session"] == sha(session) and session["version"] == VERSION
    assert cfg["fixture"] == session["fixture"] and restored(root, cfg)
    files = repository(root, session["case"])
    assert revision(files) == session["revision"]
    scope, obs = cfg["scope"], session["observed"]
    assert scope["rule"] == resolve(root, obs, cfg["assignments"]).model_dump()
    assert scope["adapter_sha"] == session["adapter"] == digest(root / "harness.py")
    assert scope["source"] == cfg["source"] and scope["fixture"]["id"] == cfg["fixture"]
    assert scope["forms"] == obs["forms"] and scope["browser"] == obs["browser"]
    assert not scope["parent"] and scope["rule"]["delete"] is None
    slots = read(root / "slots.json")
    assert slots["count"] == 2 and slots["pin"] == sha(sha(cfg))
    start = datetime.fromisoformat(slots["start"])
    calls = []

    def record(name, args, reply):
        calls.append((name, sha(args), sha(reply)))

    record(TOOLS[0], {}, dict(forms=obs["public"], columns=sorted(sample(root))))

    def checked(index, parent, current):
        item = read(root / f"run{index}.json")
        assert item["revision"] == sha(current)
        check_slot(root, index, slots["pin"], start, decision(index, parent, current), item)
        row = read_case(root, item["ref"])
        assert row["scope"] == dict(scope, parent=parent)
        assert row["result"]["release"] == "UNDECIDED"
        assert row["evidence"]["recovery"] == "RESTORED"
        if index == 1:
            assert cfg["first"] == row["id"] + "." + sha(dict(id=row["id"], scope=scope))
        return result(row, files), item["ref"]

    first, parent = checked(1, "", session["revision"])
    record(TOOLS[1], dict(assignments=cfg["assignments"]), first)
    summary = dict(
        case=session["case"],
        live=session["live"],
        first=first["gate"],
        submitted=[first["submitted"]],
        retest="NOT_RUN",
        release="UNDECIDED",
    )
    if session["case"] == "clean":
        assert first["gate"] == "PASS" and tree(root) == revision(files)
        assert not any(
            (root / n).exists() for n in ("proposal.json", "run2.json", "002-claim.json")
        )
    else:
        assert first["gate"] == "BLOCK"
        change = read(root / "proposal.json")
        reads = change["reads"]
        assert 1 <= len(reads) <= 10
        for paths in reads:
            record(TOOLS[2], dict(paths=paths), dict(sources={p: files[p] for p in paths}))
        edits = [Edit.model_validate(e) for e in change["edits"]]
        expected, candidate = proposal(files, parent, edits, reads)
        assert change == expected
        ticket = sha(change)
        record(TOOLS[3], dict(edits=change["edits"]), dict(ticket=ticket, staged=True))
        summary.update(
            reads=reads,
            proposed=sorted({e.path for e in edits}),
        )
        if not (root / "review.json").exists():
            assert session["live"] and tree(root) == revision(files)
            assert not any((root / n).exists() for n in ("run2.json", "002-claim.json"))
            record(
                TOOLS[4], dict(ticket=ticket), dict(status="REJECTED", category="FileNotFoundError")
            )
            summary.update(blocker="review_missing")
        else:
            assert tree(root) == revision(candidate)
            same = candidate == repository(root, "clean")
            review = read(root / "review.json")
            assert review == dict(ticket=ticket) or (
                same and review == dict(ticket=ticket, basis="pinned-package")
            )
            second, _ = checked(2, parent, revision(candidate))
            record(TOOLS[4], dict(ticket=ticket), second)
            summary["submitted"].append(second["submitted"])
            summary.update(
                retest=second["gate"], same_as_upstream=same, review=review.get("basis", "local")
            )
    if session["live"]:
        summary.update(verify_client(root, PROMPT, calls))
    return summary


def verify_client(root, prompt, calls):
    started = read(root / "started.json")
    trace = read(root / "client.json")
    names = [name for name, _, _ in calls]
    assert started["prompt_sha"] == hashlib.sha256(prompt.encode()).hexdigest()
    assert trace["completed"] and trace["exit"] == 0 and started["ui_receipts"] is True
    assert trace["calls"] == [dict(tool=name, complete=True) for name in names]
    assert trace["request_sha"] == [req for _, req, _ in calls]
    assert trace["reply_sha"] == [res for _, _, res in calls]
    clean = (
        trace["events"] == names
        and not trace.get("other")
        and all(trace.get(k) == [] for k in ("attempts", "extra", "errors", "diagnostics"))
    )
    return dict(
        matched=len(calls),
        strict="EXPECTED_EVENTS" if clean else "REVIEW",
        extra=len(trace["attempts"]),
        elapsed_ms=trace["elapsed_ms"],
    )


def control(root, pin):
    """Scripted controls, including a valid repair different from the upstream source."""
    trial = Trial(root, pin)
    forms = trial.inspect()["forms"]
    assignments = {c["id"]: c["label"].lower() for group in forms.values() for c in group}
    first = trial.submit(assignments)
    if first["gate"] == "BLOCK":
        case = trial.session["case"]
        path, _, fault = FAULTS[case]
        trial.sources([path])
        replacement = "(title, title, id)" if case == "storage" else "{{ post.body }}"
        ticket = trial.stage([Edit(path=path, old=fault, new=replacement)])["ticket"]
        assert not (root / "review.json").exists()
        approve(root, ticket)
        assert trial.retest(ticket)["gate"] == ("BLOCK" if case == "storage" else "PASS")


def main(mode, root, arg):
    configure(root)
    if mode == "--serve":
        return serve(root, arg)
    if mode == "--proposal":
        change = read(root / "proposal.json")
        print(dict(edits=change["edits"], ticket=sha(change)))
        return
    if mode == "--review":
        return approve(root, arg)
    if mode in ("--recheck", "--strict"):
        return verify(root)
    live = mode == "--codex"
    if mode not in ("--offline", "--codex") or arg not in {"clean", *FAULTS}:
        raise SystemExit("Use --codex or --offline with NEW_DIR and clean|storage|listing")
    pin = begin(root, arg, live)
    if live:
        args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root), pin]
        runner = runpy.run_path(str(HERE.parent / "check-local-agent.py"))
        runner["run_client"](root, args, PROMPT, TOOLS, ui_receipts=True)
    else:
        control(root, pin)
    return verify(root)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (3, 4):
        raise SystemExit("Enable assertions. Supply MODE DIRECTORY [CASE|TICKET].")
    outcome = main(
        sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3] if len(sys.argv) == 4 else ""
    )
    if outcome:
        print(outcome)
        if sys.argv[1] == "--strict" and (
            outcome.get("strict") != "EXPECTED_EVENTS"
            or outcome.get("blocker")
            or (outcome["first"] == "BLOCK" and outcome["retest"] != "PASS")
        ):
            raise SystemExit(2)
        if outcome.get("blocker") or (
            outcome["first"] == "BLOCK" and outcome["live"] and outcome["retest"] != "PASS"
        ):
            raise SystemExit(2)
