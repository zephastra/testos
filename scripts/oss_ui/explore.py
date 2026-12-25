"""Reopen the two independently inventoried read-only adapters with approved dependencies."""

import json
import sys
from pathlib import Path

from compare import application, run
from testos_cli.ui_map import load_map, reversible
from testos_cli.ui_tour import pin_map
from testos_gui.tour import Tour


def trial(
    home,
    previous,
    root,
    name,
    explore,
    coverage=False,
    mobile=False,
    paths=False,
    fields=False,
    collect=False,
    agent=False,
    agent_paths=False,
    navigation_pairs=False,
    control_context=False,
    icon_menus=False,
):
    folder = root / name
    folder.mkdir()
    prior = json.loads((previous / name / "index.json").read_bytes())
    old = prior["runs"][1]
    original, _ = load_map(previous / name / old["id"], old["sha"])
    with application(
        home, name, folder, prior["port"], True, host=Path(__file__).with_name("additional_host.py")
    ) as info:
        assert info["reference"] == prior["reference"]
        assert list(info["reference"]) == original.pages and len(info["pins"]) == 1
        assets = list(original.assets)
        if name == "dashboard":
            assets.append("/static/admin/img/selector-icons.svg")
        # The upstream footer only shows elapsed query time at this location.
        # Explicitly bind this exception in the isolated fixture, never infer it at run time.
        volatile = []
        if name == "catalog":
            volatile = [
                dict(path=route, tag="footer", ordinal=0, kind="duration")
                for route in original.pages[1:]
            ]
        # Approved public presentation behavior on the isolated light profile.
        cycles = []
        if coverage and not mobile and name == "dashboard":
            cycles = [
                dict(
                    path=route,
                    ordinal=4,
                    element="html",
                    attribute="data-theme",
                    values=["auto", "dark", "light"],
                )
                for route in original.pages
            ]
        plan, _ = pin_map(
            Tour.model_validate(
                dict(
                    original.model_dump(),
                    views=["mobile"] if mobile else original.views,
                    assets=assets,
                    resource_pins=info["pins"],
                    dynamic_text=volatile,
                    cycles=cycles,
                    navigation_pairs=navigation_pairs,
                    control_context=control_context,
                    icon_menus=icon_menus,
                )
            )
        )
        record, data = run(plan, folder, "pinned")
        info.update(runs=[record], baseline=old["sha"])
        for node in data["runs"][0]["nodes"]:
            print(
                node["page"],
                node["gaps"],
                [r["kind"] for r in reversible(node["state"], plan.pages[node["page"]])],
                flush=True,
            )
        if collect:
            from testos_cli.form_context import capture_context
            from testos_cli.ui_explore import scope

            source = folder / record["id"]
            frozen, draft = scope(source, record["sha"], 1, "forms", None)
            local = capture_context(source, frozen, draft, False)
            info["context"] = capture_context(source, frozen, draft, False, local["approval"])
        if agent:
            from testos_cli import ui_agent
            from testos_cli.ui_explore import coverage_report, verify_report

            source = folder / record["id"]
            sha = record["sha"]
            sessions = []
            refs = []
            for goal in ("forms", "navigation"):
                context = info["context"]["context"] if collect and goal == "forms" else "anonymous"
                after = ""
                # Simulate an external caller. Every new batch requires a fresh local review.
                for _ in range(3):
                    args = (source, sha, goal, 6, context)
                    reviewed = ui_agent.preview(*args, after=after)
                    if not reviewed["approval"]:
                        break
                    session = ui_agent.Session(*args, reviewed["approval"], after=after)
                    msg = session.call()
                    while msg["status"] == "READY":
                        key = msg["available"][0]["id"]
                        msg = session.call(dict(turn=msg["turn"], action=key))
                    sessions.append(msg)
                    info["scripted_sessions"] = sessions
                    (folder / "index.json").write_text(json.dumps(info, indent=2))
                    report = verify_report(source, sha, msg["run"], msg["report_sha"])
                    after = msg["run"] + ":" + msg["report_sha"]
                    refs.append(after)
                    print(name, goal, report["reason"], report["verified"], flush=True)
                    if report["reason"] != "budget":
                        break
            info["session_coverage"] = coverage_report(source, sha, refs)
            if agent_paths:
                # Only the fixed, local, read-only fixtures in this adapter opt in.
                # Capture a baseline first. Each level has its own approval and evidence.
                follow = ""
                info["path_sessions"] = []
                for _ in range(3):
                    args = (source, sha, "paths", 6, "anonymous")
                    reviewed = ui_agent.preview(*args, follow=follow)
                    if not reviewed["approval"]:
                        break
                    batch = ui_agent.Session(*args, reviewed["approval"], follow=follow)
                    msg = batch.call()
                    while msg["status"] == "READY":
                        msg = batch.call(dict(turn=msg["turn"], action=msg["available"][0]["id"]))
                    info["path_sessions"].append(msg)
                    (folder / "index.json").write_text(json.dumps(info, indent=2))
                    if msg["status"] != "FINISHED" or "report_sha" not in msg:
                        raise RuntimeError(f"Path check stopped without a receipt: {msg['status']}")
                    receipt = ui_agent.result_summary(source, sha, msg["run"], msg["report_sha"])
                    assert receipt["checks"] == msg["evidence"]
                    follow = msg["run"] + ":" + msg["report_sha"]
                    refs.append(follow)
                    print(name, "paths", msg["reason"], msg["verified"], msg["changes"], flush=True)
                    if not msg["review_required"] or msg["reason"] not in ("budget", "exhausted"):
                        break
                info["path_coverage"] = coverage_report(source, sha, refs)
                if navigation_pairs or control_context:
                    info["gap_review"] = coverage_report(source, sha, refs, review_gaps=True)[
                        "gap_review"
                    ]
        if fields:
            from testos_cli.ui_explore import explore_map, preview, verify_report

            archive = folder / record["id"]
            draft = preview(archive, record["sha"], 32, "forms", None, fields=True)
            if draft["approval"]:
                report = explore_map(
                    archive, record["sha"], 32, "forms", None, draft["approval"], fields=True
                )
                info["field_trials"] = report
                (folder / "index.json").write_text(json.dumps(info, indent=2))
                assert (
                    verify_report(archive, record["sha"], report["id"], report["report_sha"])
                    == report
                )
                print(
                    name,
                    report["reason"],
                    report["verified"],
                    "verified",
                    draft["field_review"]["unclear"],
                    "unclear",
                    flush=True,
                )
        if paths:
            from testos_cli.ui_explore import explore_map, preview, verify_report

            archive = folder / record["id"]
            draft = preview(archive, record["sha"], 10, "paths", None)
            if draft["approval"]:
                proof = explore_map(archive, record["sha"], 10, "paths", None, draft["approval"])
                info["prerequisites"] = proof
                (folder / "index.json").write_text(json.dumps(info, indent=2))
                assert (
                    verify_report(archive, record["sha"], proof["id"], proof["report_sha"]) == proof
                )
                print(
                    name,
                    proof["reason"],
                    proof["verified"],
                    "edges",
                    len(proof["dependencies"]),
                    "held",
                    len(proof["observed_only"]),
                    flush=True,
                )
        if coverage:
            from testos_cli.ui_explore import coverage_report, explore_map, preview, verify_report

            seen = set()
            info["checks"] = []
            archive = folder / record["id"]
            for goal in ("navigation", "forms"):
                draft = preview(archive, record["sha"], 32, goal, None)
                print(
                    name,
                    goal,
                    [(a["page"], a["ordinal"], a["kind"]) for a in draft["actions"]],
                    flush=True,
                )
                if not draft["approval"]:
                    continue
                report = explore_map(archive, record["sha"], 32, goal, None, draft["approval"])
                info["checks"].append(report)
                (folder / "index.json").write_text(json.dumps(info, indent=2))
                assert (
                    verify_report(archive, record["sha"], report["id"], report["report_sha"])
                    == report
                )
                by_id = {a["id"]: a for a in draft["actions"]}
                for step in report["history"]:
                    if step["result"] not in ("PASS", "FAIL"):
                        continue
                    op = by_id[step["id"]]
                    key = op["page"], op["ordinal"]
                    assert key not in seen
                    seen.add(key)
                print(name, goal, report["reason"], report["verified"], flush=True)
            info["unique_checks"] = sorted(seen)
            refs = [r["id"] + ":" + r["report_sha"] for r in info["checks"]]
            info["combined"] = coverage_report(archive, record["sha"], refs)
            assert info["combined"]["verified"] == len(seen)
        elif explore:
            from testos_cli.ui_explore import explore_map, preview, verify_report

            archive = folder / record["id"]
            draft = preview(archive, record["sha"], 12, "mixed", None)
            result = explore_map(archive, record["sha"], 12, "mixed", None, draft["approval"])
            print(name, result["reason"], result["verified"], flush=True)
            info["explorer"] = result
            assert (
                verify_report(archive, record["sha"], result["id"], result["report_sha"]) == result
            )
        (folder / "index.json").write_text(json.dumps(info, indent=2))


if __name__ == "__main__" and __debug__:
    root = Path(sys.argv[1]).resolve()
    root.mkdir()
    for name in ("dashboard", "catalog"):
        trial(
            Path(sys.argv[2]).resolve(),
            Path(sys.argv[3]).resolve(),
            root,
            name,
            "--exercise" in sys.argv,
            "--coverage" in sys.argv,
            "--mobile" in sys.argv,
            "--paths" in sys.argv,
            "--fields" in sys.argv,
            "--collect-context" in sys.argv,
            "--scripted-agent" in sys.argv or "--scripted-paths" in sys.argv,
            "--scripted-paths" in sys.argv,
            "--navigation-pairs" in sys.argv,
            "--control-context" in sys.argv,
            "--icon-menus" in sys.argv,
        )
