"""Opt-in synthetic requests. Each attempt consumes a slot even on timeout."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps/desktop"))
import local_models
from testos_cli.form_suggest import AdviceError, AnonymousForm, suggest

cases = [
    (
        "Create a sample with quantity 3, edit to 7. Check the sum of quantities.",
        1,
        9,
        "create_update",
        3,
        7,
        "sum",
    ),
    (
        "Only add a new item at the maximum allowed value. Verify the number of items.",
        10,
        15,
        "create_only",
        15,
        None,
        "count",
    ),
    (
        "新增一条虚构记录后再把数值改为另一个合法值，观察保存效果。",
        2,
        8,
        "create_update",
        None,
        None,
        "unknown",
    ),
    ("Use the form.", 0, 1, "unknown", None, None, "unknown"),
]


def main() -> None:
    extended = sys.argv[1:] == ["--approved-six-synthetic"]
    if not extended and sys.argv[1:] != ["--approved-four-synthetic"]:
        raise SystemExit("Explicit approval required")
    folder = Path(os.environ["LOCALAPPDATA"]) / "TestOS"
    key = local_models.profiles({"op": "models"}, folder)["active"]
    model = local_models.profiles({"op": "assistant", "id": key}, folder)
    batch = cases.copy()
    if extended:
        batch.extend(
            [
                (
                    "Add two samples with values -2 and 5, change the first to 0. Check sum.",
                    -2,
                    5,
                    "sequence",
                    -2,
                    None,
                    "sum",
                ),
                (
                    "Create one sample at the minimum value. Check the item count.",
                    -8,
                    3,
                    "create_only",
                    -8,
                    None,
                    "count",
                ),
            ]
        )
    out = Path("work/w68/model" if extended else "work/w67/model")
    out.mkdir(exist_ok=False)
    for n, (goal, lo, hi, purpose, a, b, expectation) in enumerate(batch, 1):
        form = AnonymousForm(
            requirement=goal, minimum=lo, maximum=hi, controls=["number", "text", "submit"]
        )
        digest = suggest(form, model)["digest"]
        path = out / f"{n}.json"
        path.write_text('{"status":"ATTEMPTED"}')
        try:
            result = suggest(form, model, digest)
            item = result["proposal"]
            good = (
                item["purpose"] == purpose
                and item["expectation"] == expectation
                and (a is None or (item["initial"], item["edited"]) == (a, b))
                and ((expectation == "unknown") == bool(item["question"].strip()))
            )
            if n == 5:
                good = good and item.get("actions") == [
                    dict(operation="create", slot=1, value=-2),
                    dict(operation="create", slot=2, value=5),
                    dict(operation="update", slot=1, value=0),
                ]
            row = {
                "case": n,
                "matches": good,
                "state": result["status"],
                "execution": result["execution"],
                "asked": bool(item.pop("question").strip()),
                "suggested": item,
            }
        except AdviceError as exc:
            row = {"case": n, "matches": False, "error": exc.category}
        except Exception as exc:
            row = {"case": n, "matches": False, "error": type(exc).__name__}
        path.write_text(json.dumps(row))
        print(row, flush=True)


if __name__ == "__main__":
    main()
