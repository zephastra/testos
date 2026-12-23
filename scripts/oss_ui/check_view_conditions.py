"""Recheck five read-only local views. Only this fixture knows their public vocabulary."""

import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from compare import application, run
from compare_control_context import inspect as inspect_baseline
from playwright.async_api import async_playwright
from testos_cli import ui_agent
from testos_cli.local_retest import read
from testos_cli.project_scan import fingerprint
from testos_cli.ui_explore import coverage_report, verify_report
from testos_cli.ui_map import load_map
from testos_cli.ui_tour import pin_map
from testos_gui.exercises import SELECTOR
from testos_gui.inspection import observe
from testos_gui.tour import SIZES, Probe, Tour

VIEWS = {
    "catalog": ("full", "blank", "reduced"),
    "dashboard": ("empty", "selected"),
}
HOST = Path(__file__).with_name("additional_host.py")
QUERY = "_nocol=note"
ENV = "TESTOS_PUBLIC_VIEW_QUERY"


def source(root):
    saved = read(root / "index.json")
    (record,) = saved["runs"]
    folder = root / record["id"]
    assert folder.resolve().parent == root
    return folder, record["sha"]


async def reference(plan, executable, name, state):
    # Read the actual DOM again under the same interception policy. No trial clicks.
    probe = Probe(plan, plan.pages[0], None, None)
    width, height = SIZES["desktop"]
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=executable)
        try:
            page = await browser.new_page(
                viewport={"width": width, "height": height},
                service_workers="block",
                accept_downloads=False,
                color_scheme="light",
                reduced_motion="reduce",
                locale="en-US",
                timezone_id="UTC",
            )
            result = await observe(page, plan.origin + probe.path, sample=False, probe=probe)
            assert not result["gaps"] and not probe.gaps
            assert probe.info["surface"] == state["surface"]
            assert probe.info["view_context"] == state["view_context"]
            if name == "dashboard":
                return await page.evaluate(
                    """selector=>{
                  const all=Array.from(document.querySelectorAll(selector));
                  const index=k=>all.indexOf(document.getElementById('id_permissions_'+k));
                  const result={};
                  for(const id of ['from','to','add','remove','remove_all']){
                    const i=index(id), e=all[i];
                    result[id]={index:i,disabled:e.disabled};
                    if(e.multiple)result[id].options=e.options.length;
                  }
                  return result;
                }""",
                    SELECTOR,
                )
            return await page.evaluate(
                """selector=>{
              const all=Array.from(document.querySelectorAll(selector));
              return {
                columns:document.querySelectorAll('th[data-column]').length,
                empty:Array.from(document.querySelectorAll('td.col-note')).some(
                  c=>!c.innerText.trim()),
                show:all.indexOf(document.querySelector('a.dropdown-show-all-columns')),
                nonblank:all.indexOf(document.querySelector('a.dropdown-not-blank'))
              };
            }""",
                SELECTOR,
            )
        finally:
            await browser.close()


def trial(home, baseline, output, name, variant):
    previous = baseline / name
    old, _ = load_map(*source(previous))
    root = output / variant
    root.mkdir()
    port = read(previous / "index.json")["port"]
    query = QUERY if variant == "reduced" else ""
    with (
        application(home, name, root, port, True, host=HOST, variant=variant) as info,
        patch.dict(os.environ, {ENV: query}),
    ):
        (path,) = info["reference"]
        assert info["pins"] == [p.model_dump() for p in old.resource_pins]
        plan, executable = pin_map(
            Tour.model_validate(
                dict(
                    old.model_dump(),
                    pages=[path],
                    max_pages=1,
                    depth=0,
                    navigation_pairs=False,
                    dynamic_text=[r.model_dump() for r in old.dynamic_text if r.path == path],
                    data_revision="local-" + variant + "-v1",
                    view_context=True,
                    view_query_sha256=hashlib.sha256(query.encode()).hexdigest() if query else None,
                )
            )
        )
        assert plan.origin == f"http://127.0.0.1:{info['port']}"
        record, data = run(plan, root, variant)
        assert record["visited"] == [path] and not data["gaps"], record["reasons"]
        state = data["runs"][0]["nodes"][0]["state"]
        lookup = asyncio.run(reference(plan, executable, name, state))
        args = (root / record["id"], record["sha"], "paths", 6)
        draft = ui_agent.preview(*args)
        assert draft["approval"] and len(draft["actions"]) <= 6
        allowed = "multi" if name == "dashboard" else "icon_menu"
        assert all(a["kind"] == allowed for a in draft["actions"])
        session = ui_agent.Session(*args, "anonymous", draft["approval"])
        msg = session.call()
        while msg["status"] == "READY":
            candidate = msg["available"][0]
            assert candidate["type"] == allowed and "context_counts" in candidate
            msg = session.call(dict(turn=msg["turn"], action=candidate["id"]))
        assert msg["status"] == "FINISHED" and msg["reason"] == "exhausted", msg["status"]
        info.update(
            runs=[record],
            reference_controls=lookup,
            histories=[msg["run"] + ":" + msg["report_sha"]],
        )
        (root / "index.json").write_text(json.dumps(info, indent=2))
        print(variant, verify_view(root, name, variant), flush=True)


def inputs(root):
    return *source(root), read(root / "index.json")["histories"]


def verify_view(root, name, variant):
    assert variant in VIEWS[name]
    folder, sha, refs = inputs(root)
    (ref,) = refs
    plan, data = load_map(folder, sha)
    assert plan.view_context and plan.data_revision == "local-" + variant + "-v1"
    assert plan.view_query_sha256 == (
        hashlib.sha256(QUERY.encode()).hexdigest() if variant == "reduced" else None
    )
    state = data["runs"][0]["nodes"][0]["state"]
    report = verify_report(folder, sha, *ref.split(":"))
    assert report["submission"] == "NOT_RUN" and report["business_result"] == "INCONCLUSIVE"
    assert report["reason"] == "exhausted" and not report["dependencies"]
    history = report["history"]
    assert history and all(
        h["operated"] and h["recovered"] and h["result"] == "PASS" for h in history
    )
    by_id = {h["id"]: h["trail"][0]["ordinal"] for h in history}
    seen = {(by_id[e["path"]], e["original"]) for e in report["observed_only"]}
    index = read(root / "index.json")
    assert index["name"] == name and index["reference"] == {plan.pages[0]: 200}
    controls = index["reference_controls"]
    context = state["view_context"]
    if name == "catalog":
        assert all(h["kind"] == "icon_menu" for h in history)
        assert all(
            e["excluded"] == "link_effect" and e["reason"] == "revealed"
            for e in report["observed_only"]
        )
        assert report["verified"] == 0 and report["supplemental_verified"] == len(history)
        group = state["menu_icons"][0]["links"]
        assert len(group) == 6 and all(m["links"] == group for m in state["menu_icons"])
        assert len(history) == len(state["menu_icons"]) == controls["columns"]
        assert len({target for _, target in seen}) == {"full": 4, "blank": 5, "reduced": 3}[variant]
        assert controls["show"] != controls["nonblank"]
        assert all(controls[k] in group for k in ("show", "nonblank"))
        assert controls["columns"] == (1 if variant == "reduced" else 2)
        assert controls["empty"] == (variant == "blank")
        assert len(context["columns"]) == controls["columns"]
        assert all(
            c["columns"] == controls["columns"] and c["cells"] == 1 for c in context["columns"]
        )
        assert sum(c["blank"] for c in context["columns"]) == int(controls["empty"])
        effects = {
            k: any(target == controls[k] for _, target in seen) for k in ("show", "nonblank")
        }
        assert effects == dict(show=variant == "reduced", nonblank=variant == "blank"), effects
    else:
        assert all(h["kind"] == "multi" for h in history)
        assert all(
            e["excluded"] == "form_action" and e["reason"] == "enabled"
            for e in report["observed_only"]
        )
        assert all(r["index"] >= 0 for r in controls.values())
        for key, r in controls.items():
            tag, _, _, disabled, _ = state["items"][r["index"]]
            assert tag == ("select" if key in ("from", "to") else "button")
            assert disabled is r["disabled"]
        assert {c["index"]: c["options"] for c in context["lists"]} == {
            controls[k]["index"]: controls[k]["options"] for k in ("from", "to")
        }
        assert all(c["selected"] == 0 for c in context["lists"])
        assert len(history) == 1 + int(variant == "selected")
        assert controls["to"]["options"] == int(variant == "selected")
        assert controls["remove"]["disabled"] and controls["add"]["disabled"]
        assert controls["remove_all"]["disabled"] == (variant == "empty")
        assert (controls["from"]["index"], controls["add"]["index"]) in seen
        activated = (controls["to"]["index"], controls["remove"]["index"]) in seen
        assert activated == (variant == "selected")
        effects = dict(
            remove_after_select=activated, remove_all_at_load=not controls["remove_all"]["disabled"]
        )
    return dict(checks=len(history), effects=effects, context=state["view_context"])


def compare_original(baseline, trial_root, name):
    """Compare the original controls with the neutral view, without transferring credit."""
    original = baseline / name
    _, _, summary, gaps = inspect_baseline(original)
    plan, data = load_map(*source(original))
    root = trial_root / ("full" if name == "catalog" else "empty")
    folder, sha, (ref,) = inputs(root)
    current, observed = load_map(folder, sha)
    assert current.resource_pins == plan.resource_pins and current.runtime == plan.runtime
    assert current.origin == plan.origin and not current.view_query_sha256
    node = observed["runs"][0]["nodes"][0]["state"]
    controls = read(root / "index.json")["reference_controls"]
    report = verify_report(folder, sha, *ref.split(":"))
    if name == "catalog":
        page = plan.pages.index(current.pages[0])
        before = next(n["state"] for n in data["runs"][0]["nodes"] if n["page"] == page)
        assert before["surface"]["structure"] == node["surface"]["structure"]
        assert before["menu_icons"] == node["menu_icons"]
        prior = {
            (e["icon"], g["ordinal"])
            for g in gaps
            if g["page"] == page
            for e in g["observations"]
            if "icon" in e
        }
        assert prior == {(e["icon"], e["original"]) for e in report["observed_only"]}
        unseen = set(before["menu_icons"][0]["links"]) - {i for _, i in prior}
        assert unseen == {controls["show"], controls["nonblank"]}
    else:
        # The new read-only edit page has different control ordinals from the add page.
        # Compare only the shape of the paired lists and the observed first trigger.
        assert current.pages[0] not in plan.pages
        commands = [
            g
            for g in gaps
            if g.get("context", {}).get("form_command") and g["reason"] == "disabled"
        ]
        assert len(commands) == 3 and len({g["page"] for g in commands}) == 1
        ((entry, action),) = [(g, e) for g in commands for e in g["observations"]]
        assert action["change"] == "enabled" and action["excluded"] == "form_action"
        before = next(n["state"] for n in data["runs"][0]["nodes"] if n["page"] == entry["page"])
        start = action["trigger"]
        first = controls["from"]["index"]
        end = controls["remove_all"]["index"]
        assert before["items"][start : start + end - first + 1] == node["items"][first : end + 1]
        assert entry["ordinal"] - start == controls["add"]["index"] - first
        assert {g["ordinal"] - start for g in commands} == {
            controls[k]["index"] - first for k in ("add", "remove", "remove_all")
        }
    return {k: summary[k] for k in ("discovered", "verified", "unverified")}


def replay(baseline, first, second):
    assert first != second
    summary = {}
    original = {}
    for name, variants in VIEWS.items():
        original[name] = compare_original(baseline, first, name)
        for variant in variants:
            left, right = first / variant, second / variant
            assert source(left)[0].name != source(right)[0].name
            assert inputs(left)[2] != inputs(right)[2]
            observed = verify_view(left, name, variant)
            assert verify_view(right, name, variant) == observed
            assert (
                read(left / "index.json")["reference_controls"]
                == read(right / "index.json")["reference_controls"]
            )
            review = coverage_report(*inputs(right), review_gaps=True, previous=inputs(left))[
                "prerequisites"
            ]
            assert not review["review_required"] and not review["changed_inventories"]
            assert len(review["triggers"]) == observed["checks"]
            summary[variant] = observed
    assert sum(item["checks"] for item in summary.values()) == 8
    print(
        json.dumps(
            dict(
                views=summary,
                original=original,
                evidence=fingerprint(summary),
                submission="NOT_RUN",
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Verification requires Python assertions")
    if sys.argv[1:2] == ["--recheck"] and len(sys.argv) == 5:
        replay(*(Path(x).resolve() for x in sys.argv[2:]))
    elif len(sys.argv) == 4 and sys.argv[1] != "--recheck":
        home, baseline, output = (Path(x).resolve() for x in sys.argv[1:])
        output.mkdir()
        for name, variants in VIEWS.items():
            for variant in variants:
                trial(home, baseline, output, name, variant)
    else:
        raise SystemExit("Use HOME BASELINE NEW_DIR or --recheck BASELINE FIRST SECOND")
