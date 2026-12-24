"""A reviewed setup and re-deployment exercise on two public Directus datasets."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic

from playwright.sync_api import sync_playwright
from testos_cli.local_retest import read, write
from testos_cli.spa import events, inspect_site, preview, sha, verified_record
from testos_cli.spa_setup import LearnedSite, compile_review, offer, review
from testos_contracts.spa import Selection, SpaSetup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_spa import client, launch, suggest  # noqa: E402
from directus_lab import APP, PG, SEED, Lab  # noqa: E402


class Fixture(Lab):
    """Only the application-specific event log requires a separate assertion."""

    def __init__(self, case):
        super().__init__()
        config = read(HERE / "directus_setup.json")
        spec = config.pop("cases")[case]
        fixture = spec.pop("fixture")
        self.initial = spec.pop("initial")
        spec["unchanged"] = sorted(set(self.initial) - set(spec["changes"]))
        spec["reads"] = config["reads"] + spec["reads"]
        self.profile = SpaSetup.model_validate_json(json.dumps(config | spec))
        self.seed_sql = {
            "default": SEED,
            "library": (HERE / "library.sql").read_text(encoding="utf8"),
        }[fixture]
        self.binding = sha([APP, PG, self.seed_sql, self.initial])
        # Directus names the journal stream after the approved item collection.
        _, kind, collection, sample = self.profile.endpoint.split("/")
        if (
            kind != "items"
            or collection not in self.profile.tables
            or sample != str(self.profile.sample)
        ):
            raise ValueError("Review the approved event stream")
        self.collection = collection

    def pins(self):
        key = str(self.profile.sample)
        changes = self.profile.changes
        return dict(
            activity=(sha([]), sha([["update", key]])),
            revisions=(sha([]), sha([[key, self.initial | changes, changes]])),
        )

    def extra_checks(self):
        # Keep the audit rules outside the cross-application compiler.
        record = json.loads(
            self.sql(f"""
          BEGIN READ ONLY;
          SELECT json_build_object(
          'activity',COALESCE((SELECT json_agg(json_build_array(action,item) ORDER BY id)
                              FROM directus_activity WHERE collection='{self.collection}'),'[]'),
          'revisions',COALESCE((SELECT json_agg(json_build_array(r.item,r.data,r.delta)
                              ORDER BY r.id) FROM directus_revisions r
                              JOIN directus_activity a ON r.activity=a.id
                              WHERE r.collection='{self.collection}' AND a.collection=r.collection
                              AND a.item=r.item),'[]'));
          COMMIT;
        """)
        )
        for revision in record["revisions"]:
            revision[1] = {k: revision[1].get(k) for k in self.initial}
        return record


def observe(folder, browser, lab, filename):
    ev = events()
    try:
        lab.start()
        site = LearnedSite(lab, lab.profile, "owner@example.com", lab.password, lab.token)
        plan = site.learn(lab.pins())
        if plan.before != lab.initial or site.revision() != lab.clean_sha:
            raise ValueError("Unexpected seed or application")
        obs = inspect_site(browser, site, plan, ev)
        if not any(
            r["method"] == "GET" and r["route"] == sha(plan.endpoint) for r in ev["requests"]
        ):
            raise ValueError("Page did not request the approved record")
        study = dict(
            profile=lab.profile.model_dump(mode="json"),
            source=lab.clean_sha,
            plan=plan.model_dump(mode="json"),
            binding=site.binding,
            learned=site.learned,
            observation=obs,
        )
        return site, plan, study
    finally:
        try:
            ev["recovery"] = lab.restore()
        finally:
            write(folder / filename, ev)


def prepare(folder, case, live):
    start = monotonic()
    folder.mkdir(parents=True)
    write(folder / "intent.json", dict(case=case, live=live))
    with Fixture(case).deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        site, plan, study = observe(folder, browser, lab, "discovery.json")
        write(folder / "study.json", study)
        browser.close()
    obs = study["observation"]
    binding = site.learned
    packet = offer(obs, binding)
    proposal = suggest(
        folder,
        "setup",
        packet,
        live,
        dict(
            fields={k: obs["proof"][k] for k in plan.changes},
            submit=next(k for k, v in obs["offer"]["buttons"].items() if v == plan.submit),
            table=binding["table"],
            columns={k: binding["columns"][k] for k in plan.changes},
        ),
    )
    draft = compile_review(study, proposal)
    write(folder / "draft.json", draft)
    result = dict(
        digest=sha(draft), seconds=round(monotonic() - start, 2), status="DRAFT", writes=0
    )
    write(folder / "prepared.json", result)
    print(json.dumps(result))


def discovery(folder, filename):
    ev = read(folder / filename)
    assert ev["recovery"] == "RESTORED" and not any(ev[key] for key in ("gaps", "denied", "writes"))


def checked(folder):
    draft = review(folder)
    intent = read(folder / "intent.json")
    case = intent["case"]
    lab = Fixture(case)
    assert draft["profile"] == lab.profile.model_dump(mode="json")
    assert draft["binding"] == sha([lab.binding, draft["profile"], draft["learned"]])
    assert draft["source"] == lab.clean_sha
    assert draft["plan"]["before"] == lab.initial
    assert {
        k: tuple(v) for k, v in draft["plan"]["projections"].items() if k != "preserved"
    } == lab.pins()
    assert sha(draft) == read(folder / "prepared.json")["digest"]
    discovery(folder, "discovery.json")
    study = read(folder / "study.json")
    if intent["live"]:
        path = folder / "setup"
        receipt = client(
            path, offer(study["observation"], study["learned"]), read(path / "proposal.json")
        )
        assert receipt == read(path / "receipt.json")
    return draft, case


def apply(folder, pin):
    start = monotonic()
    draft, case = checked(folder)
    if sha(draft) != pin:
        raise ValueError("Review the generated draft before starting any application")
    run = folder / "run"
    run.mkdir()
    write(run / "review.json", dict(digest=pin))
    proposal = read(folder / "setup/proposal.json")
    with Fixture(case).deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        site, plan, study = observe(run, browser, lab, "preflight.json")
        if compile_review(study, proposal) != draft:
            raise ValueError("Draft drift on a new copy. Review again before any edit.")
        scope = preview(site, plan, study["observation"], Selection.model_validate(draft["choice"]))
        write(run / "scope.json", scope)
        clean = launch(run, lab, browser, scope, "original", site=site)
        assert clean["result"]["gate"] == "PASS"
        broken, _, _ = lab.fault()
        fault = launch(run, lab, browser, scope, "fault", broken, site=site)
        assert fault["result"]["gate"] == "BLOCK"
        assert fault["result"]["checks"]["after.db.revisions"] == "BLOCK"
        # Reuse the pinned upstream build. No second repair session is needed to test setup.
        again = launch(run, lab, browser, scope, "retest", parent=sha(fault), site=site)
        assert again["result"]["gate"] == "PASS"
        browser.close()
    report = verify(folder)
    report["seconds"] = round(monotonic() - start, 2)
    write(run / "summary.json", report)
    print(json.dumps(report))


def verify(folder):
    draft, case = checked(folder)
    run = folder / "run"
    assert sha(draft) == read(run / "review.json")["digest"]
    discovery(run, "preflight.json")
    scope = read(run / "scope.json")
    assert all(scope[k] == draft[k] for k in ("binding", "plan", "choice", "order"))
    study = read(folder / "study.json") | dict(observation=scope["observation"])
    assert compile_review(study, read(folder / "setup/proposal.json")) == draft
    refs = {}
    ids = set()
    for name in ("original", "fault", "retest"):
        path = run / (name + ".json")
        refs[name] = sha(read(path))
        parent = run / "fault.json" if name == "retest" else None
        record = verified_record(path, refs[name], parent)
        ticket = record["ticket"]
        assert ticket["id"] not in ids
        ids.add(ticket["id"])
        assert ticket["source"] == (Lab.fault_sha if name == "fault" else Lab.clean_sha)
        assert ticket["parent"] == (refs["fault"] if parent else "")
        assert record["result"]["gate"] == ("BLOCK" if name == "fault" else "PASS")
        assert record["result"]["release"] == "UNDECIDED"
        failed = [k for k, v in record["result"]["checks"].items() if v != "PASS"]
        assert failed == (["after.db.revisions"] if name == "fault" else [])
    return dict(
        case=case,
        digest=sha(draft),
        scope=sha(scope),
        refs=refs,
        live=read(folder / "intent.json")["live"],
        writes=3,
        restored=3,
        states=["PASS", "BLOCK", "PASS"],
        injected=True,
        release="UNDECIDED",
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    for flag in ("offline", "approved-codex", "recheck"):
        group.add_argument("--" + flag, action="store_true")
    group.add_argument("--apply", metavar="REVIEWED_DIGEST")
    parser.add_argument(
        "--case", choices=tuple(read(HERE / "directus_setup.json")["cases"]), default="tasks"
    )
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.recheck:
        summary = read(folder / "run" / "summary.json")
        summary.pop("seconds")
        assert verify(folder) == summary
        print(json.dumps(summary))
    elif args.apply is not None:
        apply(folder, args.apply)
    else:
        prepare(folder, args.case, args.approved_codex)
