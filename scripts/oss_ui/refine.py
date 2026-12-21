"""Replay the local-only allowlist from the earlier, independently rendered pilot."""

import json
import sys
from pathlib import Path

from compare import NAMES, application, run
from testos_cli.ui_map import propose
from testos_cli.ui_tour import pin_map
from testos_gui.tour import Tour


def trial(root, name, prior=None):
    home = root.parent
    folder = root / name
    folder.mkdir()
    old = json.loads((home / "before" / name / "index.json").read_bytes())
    known = set(old["assets"])
    if name == "trac":
        known.add("/chrome/common/extlink.gif")
    old_run = json.loads((prior / name / "index.json").read_bytes()) if prior else None
    port = old_run["port"] if old_run else 0
    with application(home, name, folder, port=port, configured=True) as info:
        assert info["reference"] == old["reference"]
        pages = list(info["reference"])
        plan, _ = pin_map(
            Tour(
                origin="http://127.0.0.1:" + str(info["port"]),
                pages=pages[:1],
                explore="state-v1",
                discover=True,
                data_revision=name + "-configured",
                depth=5,
                max_pages=20,
            )
        )
        info.update(runs=[], reviews=[])

        def persist():
            (folder / "index.json").write_text(json.dumps(info, indent=2))

        for i in range(12):
            row, data = run(plan, folder, "round-" + str(i))
            if old_run:
                row["identical_to"] = [
                    o["id"] for o in old_run["runs"] if o["plan_hash"] == row["plan_hash"]
                ]
                if i == 0:
                    assert row["identical_to"]
            info["runs"].append(row)
            persist()
            if data["gaps"]:
                try:
                    proposal, note = propose(plan, data, "assets")
                except ValueError as error:
                    info["stopped"] = str(error)
                    break
                proposed = set(proposal.assets) - set(plan.assets)
                approved = sorted(known & proposed)
                info["reviews"].append(
                    dict(
                        mode="assets",
                        registered=approved,
                        withheld=len(proposed) - len(approved),
                        budget=note["omitted_by_budget"],
                    )
                )
                if not approved:
                    info["stopped"] = "No additional preapproved local static files"
                    break
                plan = Tour.model_validate(dict(plan.model_dump(), assets=plan.assets + approved))
            elif set(plan.pages) != set(pages):
                try:
                    proposal, _ = propose(plan, data, "pages", include_pages=pages)
                    extra = [p for p in proposal.pages if p in pages and p not in plan.pages]
                except ValueError:
                    extra = []
                if not extra:
                    info["stopped"] = "No matching observed links"
                    break
                info["reviews"].append(dict(mode="pages", registered=extra))
                plan = Tour.model_validate(dict(plan.model_dump(), pages=plan.pages + extra))
            else:
                try:
                    proposal, note = propose(plan, data, "checks")
                except ValueError as error:
                    info["stopped"] = str(error)
                    break
                assert proposal.pages == plan.pages and proposal.assets == plan.assets
                info["reviews"].append(note)
                persist()
                row, _ = run(proposal, folder, "reversible")
                if old_run:
                    assert row["plan_hash"] == old_run["runs"][-1]["plan_hash"]
                    row["identical_to"] = [old_run["runs"][-1]["id"]]
                info["runs"].append(row)
                break
        else:
            info["stopped"] = "Round limit"
        persist()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    root = Path(sys.argv[1]).resolve()
    root.mkdir()
    for case in NAMES:
        trial(
            root,
            case,
            prior=Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None,
        )
