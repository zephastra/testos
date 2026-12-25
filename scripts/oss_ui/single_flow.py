"""One approved edit, zero project callbacks for login, observation, assertions or replay."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic

from playwright.sync_api import sync_playwright
from testos_cli.local_retest import read, write
from testos_cli.spa import events, inspect_site, preview, sha, verified_record
from testos_cli.spa_flow import (
    gaps,
    generate,
    infer,
    intent_inputs,
    leaves,
    observation_bundle,
    observed_relations,
    rehearsal,
)
from testos_cli.spa_intake import bind, collect
from testos_cli.spa_journal import Stream
from testos_cli.spa_setup import LearnedSite, compile_review, offer, review
from testos_contracts.spa import Selection, SpaIntake, SpaSetup

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_spa import client, launch, suggest  # noqa: E402
from directus_lab import Lab  # noqa: E402
from grafana_lab import FAULT, FaultLab  # noqa: E402

# Only lifecycle, pinned build and fault injection come from the existing laboratories.
LABS = {
    "grafana": (FaultLab, lambda lab: FAULT, sha(FaultLab.original), sha(FAULT)),
    "directus": (Lab, lambda lab: lab.fault()[0], Lab.clean_sha, Lab.fault_sha),
}


def permissions(case):
    asset = read(HERE / "single_flow.json")[case]
    asset.pop("profile", None)
    asset.pop("case", None)
    rules = read(HERE / "edit_permissions.json")[case]
    asset["permissions"] = rules
    scope = SpaIntake.model_validate_json(
        json.dumps(
            {
                **{k: v for k, v in rules.items() if k != "rehearsal_label"},
                "before": asset["before"],
                "sign_in": asset["sign_in"],
            }
        )
    )
    return asset, scope


def laboratory(asset):
    lab = LABS[asset["environment"]][0]()
    if "permissions" in asset:
        lab.authorization = asset["permissions"]
    return lab


def load(case):
    """Legacy evidence only."""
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
        streams=streams,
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


def intake_score(asset, profile, proposal, live):
    """Count new settings separately from values already provided as permissions."""
    owner = dict(asset["permissions"])
    owner["login"] = dict(path=owner.pop("login_path"), option=owner.pop("option", None))
    owner["submit"] = owner.pop("rehearsal_label")
    settings = leaves(profile.model_dump(mode="json"))
    total = len(settings) + len(leaves(proposal))
    acquired = sorted(settings.keys() - leaves(owner).keys())
    model = len(leaves(proposal)) if live else 0
    return dict(
        supplied_permission_values=len(leaves(asset["permissions"])),
        baseline_values=len(asset["before"]),
        profile_and_selection_values=total,
        derived_paths=acquired,
        model_choices=model,
        new_value_percent=round(100 * (len(acquired) + model) / total, 2),
    )


def observe(
    folder,
    lab,
    browser,
    asset,
    *,
    scope=None,
    live=None,
    profile=None,
    grant=None,
    observed_only=False,
):
    ev = events()
    dry = events()
    try:
        lab.start()
        if lab.revision() != LABS[asset["environment"]][2]:
            raise ValueError("Unexpected clean build")
        if profile is None:
            assert live is not None and scope is not None
            obs, binding, acquired = collect(
                browser,
                lab,
                scope,
                asset["identity"],
                asset["auth"] == "basic",
                asset["columns"],
                ev,
            )
            write(folder / "intake.json", acquired)
            action = asset["permissions"]["rehearsal_label"]
            fallback = None
            if not live:
                fallback = dict(
                    fields={k: obs["proof"][k] for k in scope.changes},
                    columns={k: binding["columns"][k] for k in scope.changes},
                    table=binding["table"],
                    submit=next(k for k, v in obs["offer"]["buttons"].items() if v == action),
                )
            proposal = suggest(folder, "setup", offer(obs, binding), live, fallback)
            grant = bind(scope, acquired, obs, proposal, action)
            site, plan = site_for(lab, asset, grant, grant)
            assert site.learned == binding
            shape = acquired["login"]
            storage = observed_relations(site, plan)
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
            profile, score = generate(
                grant, obs, proposal, facts, live, observed_only=observed_only
            )
            write(
                folder / "generation.json",
                dict(
                    observed=facts,
                    score=score,
                    intake=intake_score(asset, profile, proposal, live),
                ),
            )
            print(json.dumps(score), flush=True)
            site, plan = site_for(lab, asset, grant, profile)
        else:
            site, plan = site_for(lab, asset, grant, profile)
            obs = inspect_site(browser, site, plan, ev)
        return site, plan, study_for(site, profile, plan, obs)
    finally:
        try:
            ev["recovery"] = lab.restore()
        finally:
            write(folder / "discovery.json", ev)
            write(folder / "rehearsal.json", dry)
            print("Discovery", ev["denied"], dry["denied"], ev.get("recovery"), flush=True)


def prepare(folder, case, live, observed_only):
    start = monotonic()
    folder.mkdir(parents=True)
    asset, scope = permissions(case)
    write(folder / "intent.json", dict(case=case, live=live, intake=1, observed_only=observed_only))
    with laboratory(asset).deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        _, _, study = observe(
            folder, lab, browser, asset, scope=scope, live=live, observed_only=observed_only
        )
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


def resolve_grant(folder, intent):
    if "intake" not in intent:
        return load(intent["case"])
    assert intent["intake"] == 1
    asset, scope = permissions(intent["case"])
    acquired = read(folder / "intake.json")
    facts = read(folder / "generation.json")["observed"]
    assert acquired == dict(login=facts["login"], sample=facts["storage"]["sample"])
    assert scope.sign_in == facts["screen"]
    grant = bind(
        scope,
        acquired,
        read(folder / "study.json")["observation"],
        read(folder / "setup/proposal.json"),
        asset["permissions"]["rehearsal_label"],
    )
    return asset, grant


def checked(folder):
    intent = read(folder / "intent.json")
    asset, grant = resolve_grant(folder, intent)
    study = read(folder / "study.json")
    path = folder / "setup"
    proposal = read(path / "proposal.json")
    generated = read(folder / "generation.json")
    profile, score = generate(
        grant,
        study["observation"],
        proposal,
        generated["observed"],
        intent["live"],
        observed_only=intent.get("observed_only", False),
    )
    assert score == generated["score"]
    if "intake" in intent:
        assert generated["intake"] == intake_score(asset, profile, proposal, intent["live"])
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
    _, grant = resolve_grant(folder, intent)
    facts = read(folder / "generation.json")["observed"]
    obs = read(folder / "study.json")["observation"]
    proposal = read(folder / "setup/proposal.json")
    inputs = (
        intent_inputs(grant)
        if intent.get("observed_only")
        else gaps(infer(obs, proposal, facts), grant)
    )
    destination.mkdir(parents=True)
    write(
        destination / "observations.json",
        observation_bundle(obs, proposal, facts, intent.get("observed_only", False)),
    )
    write(destination / "inputs.json", inputs)
    print(
        json.dumps(
            {
                "expected_profile_digest": sha(draft["profile"]),
                "observed_only": intent.get("observed_only", False),
            }
        )
    )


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
    _, broken, _, _ = LABS[asset["environment"]]
    _, grant = resolve_grant(folder, intent)
    with laboratory(asset).deployed() as lab, sync_playwright() as pw:
        browser = pw.chromium.launch()
        site, plan, study = observe(run, lab, browser, asset, profile=profile, grant=grant)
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
    parser.add_argument(
        "--observed-only",
        action="store_true",
        help="Draft from the observed edit and operator goal only",
    )
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.observed_only and not (args.approved_codex or args.offline):
        parser.error("--observed-only applies to new drafts only")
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
        prepare(
            folder,
            args.approved_codex or args.offline,
            bool(args.approved_codex),
            args.observed_only,
        )
