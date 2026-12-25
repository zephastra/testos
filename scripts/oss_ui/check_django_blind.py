"""Test the pinned upstream Django application. No client or write outside the trial by default."""

import os
import re
import runpy
import sys
from datetime import datetime
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from playwright.sync_api import sync_playwright
from testos_cli.form_check import digest
from testos_cli.local_fixture import Fixture
from testos_cli.local_retest import read, write
from testos_cli.local_verification import browser_pin
from testos_cli.project_scan import fingerprint as sha
from testos_cli.ui_agent_policy import Slots, check_slot
from testos_gui.browser_case import OfflinePage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import django_student as app  # noqa: E402
from check_flaskr_blind import TOOLS, Trial, configure, decision, serve_trial, verify_client  # noqa: E402
from flaskr_worktree import Edit, install, staged  # noqa: E402

PROMPT = """Check an isolated public student directory. A new record and its edit must each
save all text, preserve unrelated records and show the results. Form controls must
have accessible names matching their visible captions. Use only testos MCP tools
sequentially. First inspect_forms, then infer a result column for each anonymous
control on both pages and call try_control with all assignments once. Stop if ambiguous.
If PASS, stop. Only on BLOCK, inspect relevant files with read_sources, diagnose the
failure and stage a minimal fix using exact replacements in inspected application
templates. Preserve captions, layout, form behavior, permissions and validation.
Immediately call retest once with the returned ticket. It waits for local review.
Never modify tests or checks. Stop on rejection. Do not use other tools or commands."""


def offer(root, cfg):
    return dict(forms=cfg["observed"]["public"], columns=sorted(app.sample(root)))


def proposal(files, parent, reads, edits):
    assert 0 < len(reads) <= 10 and all(g and set(g) <= files.keys() for g in reads)
    candidate = staged(files, edits, {path for g in reads for path in g}, prefix="app/templates/")
    data = dict(
        parent=parent,
        before=app.revision(files),
        after=app.revision(candidate),
        reads=reads,
        edits=[e.model_dump() for e in edits],
    )
    return data, candidate


def check_proposal(root):
    data = read(root / "proposal.json")
    original = app.repository(root)
    parent = sha(read(root / "run1.json"))
    expected, candidate = proposal(
        original, parent, data["reads"], [Edit.model_validate(e) for e in data["edits"]]
    )
    assert data == expected
    return data, candidate


def begin(root, live):
    key = app.prepare(root)
    obs = app.discover(root, key)
    cfg = dict(
        key=key,
        live=live,
        version=app.COMMIT,
        seed=digest(root / "seed.sqlite"),
        observed=obs,
        browsers=os.environ["PLAYWRIGHT_BROWSERS_PATH"],
        revision=app.revision(app.repository(root)),
    )
    assert app.tree(root) == cfg["revision"]
    write(root / "blind.json", cfg)
    return sha(cfg)


def reply(row, files):
    summary = row["result"].copy()
    if not row["parent"] and summary["gate"] == "BLOCK":
        summary["files"] = sorted(files)
    return summary


class StudentTrial(Trial):
    def __init__(self, root, pin):
        self.root = root
        self.session = read(root / "blind.json")
        assert sha(self.session) == pin
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = self.session["browsers"]
        self.files = app.repository(root)
        assert app.tree(root) == app.revision(self.files) == self.session["revision"]
        self.state = "start"
        self.reads = []

    def inspect(self):
        assert self.state == "start"
        self.state = "observed"
        return offer(self.root, self.session)

    def run(self, index, parent, current):
        def execute():
            events = app.execute(self.root, self.cfg, current)
            row = dict(
                parent=parent,
                plan=sha(self.cfg),
                revision=sha(current),
                events=events,
                result=app.verdict(self.cfg, events),
            )
            write(self.root / f"run{index}.json", row)
            return dict(ref=sha(row), revision=sha(current))

        item = self.slots.run(index, decision(index, parent, current), execute)
        row = read(self.root / f"run{index}.json")
        assert sha(row) == item["ref"]
        return reply(row, self.files), item["ref"]

    def submit(self, assignments):
        assert self.state == "observed"
        self.state = "closed"
        self.cfg = app.plan(self.root, self.session, assignments)
        write(self.root / "plan.json", self.cfg)
        self.slots = Slots(self.root, sha(self.cfg), 2)
        result, self.parent = self.run(1, "", self.session["revision"])
        if result["gate"] == "BLOCK":
            self.state = "blocked"
        return result

    def stage(self, edits):
        assert self.state == "blocked"
        self.state = "closed"
        change, self.candidate = proposal(self.files, self.parent, self.reads, edits)
        self.ticket = sha(change)
        write(self.root / "proposal.json", change)
        self.state = "staged"
        return dict(staged=True, ticket=self.ticket)

    def retest(self, ticket):
        assert self.state == "staged" and ticket == self.ticket
        self.state = "closed"
        until = monotonic() + 240
        while not (self.root / "review.json").exists() and monotonic() < until:
            sleep(0.4)
        assert read(self.root / "review.json") == dict(ticket=ticket)
        change, candidate = check_proposal(self.root)
        assert sha(change) == ticket and candidate == self.candidate
        assert self.cfg == read(self.root / "plan.json")
        assert app.tree(self.root) == change["before"]
        install(self.root, self.files, candidate, prefix="app/templates/")
        return self.run(2, self.parent, change["after"])[0]


def verify(root):
    cfg = read(root / "blind.json")
    plan = read(root / "plan.json")
    files = app.repository(root)
    assert cfg["version"] == app.COMMIT and cfg["revision"] == app.revision(files)
    compiled = app.plan(root, cfg, plan["assignments"])
    if compiled["script"] != plan["script"]:
        # Old recordings can only use the archived adapter digest. Never execute the archive.
        assert re.fullmatch("[a-f0-9]{64}", plan["script"])
        saved = root.parent / (plan["script"] + ".py")
        assert digest(saved) == plan["script"]
        compiled["script"] = plan["script"]
    assert plan == compiled
    slots = read(root / "slots.json")
    assert slots["count"] == 2 and slots["pin"] == sha(sha(plan))
    start = datetime.fromisoformat(slots["start"])
    calls = []

    def record(name, args, response):
        calls.append((name, sha(args), sha(response)))

    def run(index, parent, revision):
        row = read(root / f"run{index}.json")
        assert (
            row["plan"] == sha(plan)
            and row["parent"] == parent
            and row["revision"] == sha(revision)
        )
        item = dict(ref=sha(row), revision=row["revision"])
        check_slot(root, index, slots["pin"], start, decision(index, parent, revision), item)
        assert row["events"]["recovery"] == "RESTORED"
        assert row["result"] == app.verdict(plan, row["events"])
        assert row["result"]["release"] == "UNDECIDED"
        return row

    record(TOOLS[0], {}, offer(root, cfg))
    if not (root / "run1.json").exists():
        assert cfg["live"] and app.tree(root) == cfg["revision"]
        assert read(root / "001-execution.json")["record"]["status"] == "FAILED"
        record(
            TOOLS[1],
            dict(assignments=plan["assignments"]),
            dict(status="REJECTED", category="ValueError"),
        )
        return dict(
            live=True,
            runs=[],
            execution="FAILED",
            release="UNDECIDED",
            **verify_client(root, PROMPT, calls),
        )
    first = run(1, "", cfg["revision"])
    record(TOOLS[1], dict(assignments=plan["assignments"]), reply(first, files))
    rows = [first]
    expected = cfg["revision"]
    if (root / "proposal.json").exists():
        assert first["result"]["gate"] == "BLOCK"
        change, candidate = check_proposal(root)
        for paths in change["reads"]:
            record(TOOLS[2], dict(paths=paths), dict(sources={p: files[p] for p in paths}))
        ticket = sha(change)
        assert read(root / "review.json") == dict(ticket=ticket)
        record(TOOLS[3], dict(edits=change["edits"]), dict(staged=True, ticket=ticket))
        expected = app.revision(candidate)
        second = run(2, sha(first), expected)
        record(TOOLS[4], dict(ticket=ticket), reply(second, files))
        assert [s["body"] for s in first["events"]["steps"]] == [
            s["body"] for s in second["events"]["steps"]
        ]
        rows.append(second)
    else:
        assert not any((root / p).exists() for p in ("run2.json", "002-claim.json", "review.json"))
    assert app.tree(root) == expected
    result = dict(
        live=cfg["live"],
        version=app.COMMIT,
        plan=sha(plan),
        runs=[
            dict(
                ref=sha(r),
                parent=r["parent"],
                gate=r["result"]["gate"],
                business=r["result"]["business"],
                labels=r["events"]["audits"],
                http=[s["status"] for s in r["events"]["steps"]],
                recovery=r["events"]["recovery"],
            )
            for r in rows
        ],
        release="UNDECIDED",
    )
    if cfg["live"]:
        result.update(verify_client(root, PROMPT, calls))
    return result


def focus_probe(root):
    """Replay caption clicks separately, without changing the recorded acceptance criteria."""
    result = verify(root)
    cfg = read(root / "blind.json")
    copy = Fixture(root, cfg["key"])
    engine, exe = browser_pin()
    assert engine == cfg["observed"]["browser"] and result["runs"]
    client = app.client(root, copy)
    clicks = {}
    paths = [app.SCOPE["create"], app.SCOPE["edit"].format(id=app.SCOPE["sample"])]
    with copy.exclusive(), sync_playwright() as pw:
        copy.begin(uuid4().hex)
        try:
            browser = pw.chromium.launch(executable_path=exe)
            tab = OfflinePage(browser)
            for op, path in zip(app.OPS, paths, strict=True):
                tab.load(path, app.get(client, copy, path))
                fields = tab.page.locator('form input[type="text"]').all()
                assert len(fields) == len(cfg["observed"]["controls"][op])
                clicks[op] = []
                for field in fields:
                    tab.page.get_by_text(app.caption(field), exact=True).click()
                    tab.check(path)
                    clicks[op].append(field.evaluate("e => e === document.activeElement"))
            browser.close()
        finally:
            recovery = copy.restore()
        assert copy.matches() and recovery == "UNCHANGED"
    return dict(revision=sha(app.tree(root)), focused=clicks, recovery=recovery)


def main(mode, root, arg):
    configure(root)
    if mode == "--focus":
        return focus_probe(root)
    if mode == "--serve":
        return serve_trial(StudentTrial(root, arg))
    if mode in ("--review", "--proposal"):
        change, _ = check_proposal(root)
        assert app.tree(root) == change["before"]
        if mode == "--proposal":
            print(dict(edits=change["edits"], ticket=sha(change)))
            return
        assert arg == sha(change) and not (root / "client.json").exists()
        return write(root / "review.json", dict(ticket=arg))
    if mode in ("--recheck", "--strict"):
        return verify(root)
    if mode not in ("--offline", "--codex"):
        raise SystemExit(
            "Use --offline, --codex, --proposal, --review, --recheck, --strict or --focus"
        )
    live = mode == "--codex"
    pin = begin(root, live)
    if live:
        args = ["-I", "-B", str(Path(__file__).resolve()), "--serve", str(root), pin]
        runner = runpy.run_path(str(HERE.parent / "check-local-agent.py"))
        runner["run_client"](root, args, PROMPT, TOOLS, ui_receipts=True, local_review=True)
    else:
        # Scripted transport control only. No inference claims.
        trial = StudentTrial(root, pin)
        trial.inspect()
        trial.submit(
            {
                k: v
                for group in trial.session["observed"]["controls"].values()
                for k, v in group.items()
            }
        )
    return verify(root)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (3, 4):
        raise SystemExit("Enable assertions and provide MODE DIR [TICKET]")
    output = main(
        sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3] if len(sys.argv) == 4 else ""
    )
    if output:
        print(output)
        if (
            sys.argv[1] == "--strict"
            and output.get("strict") != "EXPECTED_EVENTS"
            or output.get("live")
            and (not output["runs"] or output["runs"][-1]["gate"] != "PASS")
        ):
            raise SystemExit(2)
