"""Offline comparison of one pinned inventory with two independent context runs."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

from testos_cli.local_retest import read
from testos_cli.ui_explore import coverage_report, verify_report
from testos_cli.ui_map import load_map


def inspect(root):
    index = read(root / "index.json")
    (source,) = index["runs"]
    assert re.fullmatch(r"tour-[a-f0-9]{32}", source["id"])
    folder = root / source["id"]
    assert folder.resolve() == folder
    sha = source["sha"]
    plan, data = load_map(folder, sha)
    inventory = [
        (node["page"], node["state"]["surface"]["structure"], node["state"]["total"])
        for node in data["runs"][0]["nodes"]
    ]
    refs = index["path_coverage"]["histories"]
    summary = coverage_report(folder, sha, refs, review_gaps=True)
    gaps = summary.pop("gap_review")
    summary.pop("disabled_commands", None)
    assert gaps == index["gap_review"] and summary == index["path_coverage"]
    assert not summary["failed"]
    for ref in refs:
        result = verify_report(folder, sha, *ref.split(":"))
        assert result["submission"] == "NOT_RUN" and result["business_result"] == "INCONCLUSIVE"
        assert all(
            e["operated"] and e["recovered"] and e["result"] == "PASS" for e in result["history"]
        )
    summary.pop("source")
    summary.pop("histories")
    return plan.model_dump(), inventory, summary, gaps


def compare(original, first, second, *, menus=False):
    assert len({original, first, second}) == 3
    assert len({read(p / "index.json")["runs"][0]["id"] for p in (original, first, second)}) == 3
    plan, inventory, summary, old = inspect(original)
    if menus:
        assert plan["control_context"] and "icon_menus" not in plan
        expected = dict(plan, icon_menus=True)
    else:
        assert "control_context" not in plan
        expected = dict(plan, control_context=True)
    current, inventory1, summary1, gaps = inspect(first)
    assert (current, inventory1, summary1) == (expected, inventory, summary)
    assert inspect(second) == (expected, inventory, summary, gaps)
    if menus:
        return compare_menus(first, second, old, gaps)
    assert [
        {k: v for k, v in g.items() if k not in ("context", "next_review")} for g in gaps
    ] == old
    groups = Counter(
        (g["page"], g["context"]["group"]) for g in gaps if "group" in g.get("context", {})
    )
    return dict(
        discovered=summary["discovered"],
        verified=summary["verified"],
        unverified=summary["unverified"],
        group_sizes=sorted(groups.values()),
        form_commands=sum(g.get("context", {}).get("form_command", False) for g in gaps),
        empty_list_contexts=sum(bool(g.get("context", {}).get("empty_lists")) for g in gaps),
        observed_changes=sum(bool(g["observations"]) for g in gaps),
        submission="NOT_RUN",
    )


def compare_menus(first, second, old, gaps):
    def inputs(root):
        index = read(root / "index.json")
        source = index["runs"][0]
        return root / source["id"], source["sha"], index["path_coverage"]["histories"]

    current = coverage_report(*inputs(second), review_gaps=True, previous=inputs(first))
    review = current["prerequisites"]
    assert not review["review_required"] and not review["changed_inventories"]
    icons = [r for r in review["triggers"] if r["source"] == "icon"]
    revealed = set()
    for new, prior in zip(gaps, old, strict=True):
        extra = [e for e in new["observations"] if "icon" in e]
        if not extra:
            assert new == prior
            continue
        assert new["next_review"] == "review_excluded_effect" and new["reason"] == "hidden"
        assert (
            dict(
                new,
                observations=[e for e in new["observations"] if "icon" not in e],
                next_review=prior["next_review"],
            )
            == prior
        )
        for e in extra:
            assert e["change"] == "revealed" and e["excluded"] == "link_effect"
            assert e["trigger"] is None
            revealed.add((new["page"], e["icon"], new["ordinal"]))
    assert revealed == {
        (row["page"], row["index"], effect["ordinal"]) for row in icons for effect in row["current"]
    }
    return dict(
        discovered=current["discovered"],
        verified=current["verified"],
        unverified=current["unverified"],
        supplemental_icons=len(icons),
        revealed_pairs=len(revealed),
        unique_links=len({(p, i) for p, _, i in revealed}),
        repeated_triggers=len(review["triggers"]),
        disabled_commands=current["disabled_commands"],
        submission="NOT_RUN",
    )


if __name__ == "__main__" and __debug__:
    menus = sys.argv[1:2] == ["--menus"]
    args = sys.argv[2:] if menus else sys.argv[1:]
    if len(args) != 3:
        raise SystemExit("Use [--menus] BASELINE_DIR FIRST_DIR SECOND_DIR for one adapter")
    print(json.dumps(compare(*(Path(arg).resolve() for arg in args), menus=menus)))
