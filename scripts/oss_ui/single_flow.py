"""One approved edit, zero project callbacks for login, observation, assertions or replay."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic

from playwright.sync_api import sync_playwright
from testos_cli.local_retest import read, write
from testos_cli.spa import events, inspect_site, preview, sha, verified_record
from testos_cli.spa_flow import gaps, generate, infer, login_shape, observed_relations, rehearsal
from testos_cli.spa_journal import Stream, journal
from testos_cli.spa_setup import LearnedSite, compile_review, offer, review
from testos_contracts.spa import Selection, SpaSetup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_grafana import FAULT, Trial  # noqa: E402
from check_spa import client, launch, suggest  # noqa: E402
from directus_lab import Lab  # noqa: E402

# Only lifecycle, pinned build and fault injection come from the existing laboratories.
LABS = {
    "grafana": (Trial, lambda lab: FAULT, sha(Trial.original), sha(FAULT)),
    "directus": (Lab, lambda lab: lab.fault()[0], Lab.clean_sha, Lab.fault_sha),
}


def load(case):
    asset = read(HERE / "single_flow.json")[case]
    profile = read(HERE / asset["profile"])
    if "case" in asset:
        overlay = profile.pop("cases")[asset["case"]]
        overlay.pop("fixture")
        assert overlay.pop("initial") == asset["before"]
        overlay["unchanged"] = sorted(set(asset["before"]) - set(overlay["changes"]))
        overlay["reads"] = profile["reads"] + overlay["reads"]
        profile.update(overlay)
    grant = SpaSetup.model_validate_json(json.dumps(profile))
    return asset, grant


def site_for(lab, asset, grant, profile):
    streams = {k: Stream.model_validate_json(json.dumps(v)) for k, v in asset["streams"].items()}
    assert streams.keys() == asset["expected"].keys()
    assert asset["auth"] in ("basic", "bearer")
    site = LearnedSite(
        lab,
        profile,
        asset["identity"],
        lab.password,
        lab.token,
        basic=asset["auth"] == "basic",
        projection=asset["columns"],
        checks=lambda: journal(lab.sql, streams),
    )
    pins = {k: (sha([]), sha(v)) for k, v in asset["expected"].items()}
    plan = site.learn(pins)
    assert (
        plan.before == asset["before"]
        and plan.projections["preserved"] == (asset["preserved"],) * 2
    )
    site.binding = sha([asset, grant.model_dump(mode="json"), site.binding])
    return site, plan


def study_for(site, profile, plan, obs):
    return dict(
        profile=profile.model_dump(mode="json"),
        source=site.revision(),
        plan=plan.model_dump(mode="json"),
        binding=site.binding,
        learned=site.learned,
        observation=obs,
    )


def observe(folder, lab, browser, case, *, live=None, profile=None):
    asset, grant = load(case)
    ev = events()
    dry = events()
    try:
        lab.start()
        if lab.revision() != LABS[asset["environment"]][2]:
            raise ValueError("Unexpected clean build")
        site, plan = site_for(lab, asset, grant, profile or grant)
        obs = inspect_site(browser, site, plan, ev)
        if profile is None:
            assert live is not None
            shape = login_shape(browser, site, asset["sign_in"])
            storage = observed_relations(site, plan)
            print("Sign-in shape", sorted(shape), "related", storage["tables"], flush=True)
            mapping = site.learned["columns"]
            fallback = dict(
                fields={k: obs["proof"][k] for k in grant.changes},
                columns={k: mapping[k] for k in grant.changes},
                table=site.learned["table"],
                submit=next(k for k, v in obs["offer"]["buttons"].items() if v == grant.submit),
            )
            proposal = suggest(folder, "setup", offer(obs, site.learned), live, fallback)
            draft = compile_review(study_for(site, grant, plan, obs), proposal)
            wire = rehearsal(
                browser, site, plan, obs, Selection.model_validate(draft["choice"]), dry
            )
            facts = dict(wire=wire, storage=storage, login=shape, screen=asset["sign_in"])
            if "repeat_offer" in dry:
                facts["extra_hints"] = sorted(
                    set(dry["repeat_offer"]["buttons"].values())
                    - set(obs["offer"]["buttons"].values())
                )
            profile, score = generate(grant, obs, proposal, facts, live)
            write(folder / "generation.json", dict(observed=facts, score=score))
            print(json.dumps(score), flush=True)
            site, plan = site_for(lab, asset, grant, profile)
        return site, plan, study_for(site, profile, plan, obs)
    finally:
        try:
            ev["recovery"] = lab.restore()
        finally:
            write(folder / "discovery.json", ev)
            write(folder / "rehearsal.json", dry)
            print("Discovery", ev["denied"], dry["denied"], ev.get("recovery"), flush=True)


def prepare(folder, case, live):
    start = monotonic()
    folder.mkdir(parents=True)
    asset, _ = load(case)
    write(folder / "intent.json", dict(case=case, live=live))
    with LABS[asset["environment"]][0]().deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        _, _, study = observe(folder, lab, browser, case, live=live)
        browser.close()
        write(folder / "study.json", study)
    draft = compile_review(study, read(folder / "setup/proposal.json"))
    write(folder / "draft.json", draft)
    result = dict(digest=sha(draft), seconds=round(monotonic() - start, 2), writes=0)
    write(folder / "prepared.json", result)
    print(json.dumps(result))


def check_probe(folder, plan):
    for filename in ("discovery", "rehearsal"):
        ev = read(folder / (filename + ".json"))
        assert not any(ev[k] for k in ("gaps", "writes", "denied"))
        if filename == "discovery":
            assert ev["recovery"] == "RESTORED"
            assert dict(method="GET", route=sha(plan["endpoint"])) in ev["requests"]


def checked(folder):
    intent = read(folder / "intent.json")
    asset, grant = load(intent["case"])
    study = read(folder / "study.json")
    path = folder / "setup"
    proposal = read(path / "proposal.json")
    generated = read(folder / "generation.json")
    profile, score = generate(
        grant, study["observation"], proposal, generated["observed"], intent["live"]
    )
    assert score == generated["score"]
    draft = review(folder)
    check_probe(folder, draft["plan"])
    assert profile.model_dump(mode="json") == draft["profile"]
    assert sha(draft) == read(folder / "prepared.json")["digest"]
    packet = offer(study["observation"], study["learned"])
    assert packet == read(path / "packet.json")
    if intent["live"]:
        assert client(path, packet, proposal) == read(path / "receipt.json")
    else:
        assert not (path / "receipt.json").exists()
    return intent, asset, profile, draft


def export_observations(folder, destination):
    intent, _, _, draft = checked(folder)
    _, grant = load(intent["case"])
    facts = read(folder / "generation.json")["observed"]
    obs = read(folder / "study.json")["observation"]
    proposal = read(folder / "setup/proposal.json")
    inputs = gaps(infer(obs, proposal, facts), grant)
    destination.mkdir(parents=True)
    write(
        destination / "observations.json",
        dict(format="edit-observations/1", observation=obs, selection=proposal, facts=facts),
    )
    write(destination / "inputs.json", inputs)
    print(json.dumps({"expected_profile_digest": sha(draft["profile"])}))


def verify(folder):
    intent, asset, _, draft = checked(folder)
    run = folder / "run"
    check_probe(run, draft["plan"])
    assert read(run / "approval.json") == dict(digest=sha(draft))
    scope = read(run / "scope.json")
    assert all(scope[k] == draft[k] for k in ("binding", "plan", "order", "choice"))
    study = read(folder / "study.json") | dict(observation=scope["observation"])
    assert compile_review(study, read(folder / "setup/proposal.json")) == draft
    refs = {}
    ids = set()
    _, _, clean_pin, fault_pin = LABS[asset["environment"]]
    for stage in ("original", "fault", "retest"):
        p = run / (stage + ".json")
        refs[stage] = sha(read(p))
        fault = stage == "fault"
        parent = run / "fault.json" if stage == "retest" else None
        record = verified_record(p, refs[stage], parent)
        ticket = record["ticket"]
        assert ticket["id"] not in ids
        ids.add(ticket["id"])
        assert ticket["parent"] == (refs["fault"] if parent else "")
        assert ticket["source"] == (fault_pin if fault else clean_pin)
        result = record["result"]
        assert result["gate"] == ("BLOCK" if fault else "PASS")
        assert result["release"] == "UNDECIDED"
        failures = {k: v for k, v in result["checks"].items() if v != "PASS"}
        assert failures == ({asset["fault"]: "BLOCK"} if fault else {})
        ev = record["evidence"]
        if fault and "mutated" in asset:
            assert ev["after"]["db.preserved"] == sha(asset["mutated"])
        assert ev["recovery"] == "RESTORED" and len(ev["writes"]) == 1
    return dict(
        scope=sha(scope),
        refs=refs,
        states=["PASS", "BLOCK", "PASS"],
        injected=True,
        release="UNDECIDED",
        live=intent["live"],
        writes=3,
        restored=3,
        score=read(folder / "generation.json")["score"],
    )


def apply(folder, pin):
    start = monotonic()
    intent, asset, profile, draft = checked(folder)
    if sha(draft) != pin:
        raise ValueError("Unapproved digest")
    run = folder / "run"
    run.mkdir()
    write(run / "approval.json", dict(digest=pin))
    factory, broken, _, _ = LABS[asset["environment"]]
    with factory().deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        site, plan, study = observe(run, lab, browser, intent["case"], profile=profile)
        if compile_review(study, read(folder / "setup/proposal.json")) != draft:
            raise ValueError("Preflight mismatch")
        scope = preview(site, plan, study["observation"], Selection.model_validate(draft["choice"]))
        write(run / "scope.json", scope)
        assert launch(run, lab, browser, scope, "original", site=site)["result"]["gate"] == "PASS"
        bad = launch(run, lab, browser, scope, "fault", broken(lab), site=site)
        assert bad["result"]["gate"] == "BLOCK"
        assert {k: v for k, v in bad["result"]["checks"].items() if v != "PASS"} == {
            asset["fault"]: "BLOCK"
        }
        again = launch(run, lab, browser, scope, "retest", parent=sha(bad), site=site)
        assert again["result"]["gate"] == "PASS"
        browser.close()
    summary = verify(folder)
    summary["seconds"] = round(monotonic() - start, 2)
    write(run / "summary.json", summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--approved-codex", choices=tuple(read(HERE / "single_flow.json")))
    group.add_argument("--offline", choices=tuple(read(HERE / "single_flow.json")))
    group.add_argument("--apply")
    group.add_argument("--recheck", action="store_true")
    group.add_argument("--export", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    folder = args.folder.resolve()
    if args.export:
        export_observations(folder, args.export)
    elif args.recheck:
        report = read(folder / "run/summary.json")
        report.pop("seconds")
        assert verify(folder) == report
        print(json.dumps(report))
    elif args.apply is not None:
        apply(folder, args.apply)
    else:
        prepare(folder, args.approved_codex or args.offline, bool(args.approved_codex))
