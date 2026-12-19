"""Local W4.UI.8 planner evaluation. Offline unless specific live cases are requested."""

import argparse
import asyncio
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from testos_cli.ui_client import identity, prepare
from testos_gui.tour import run_tour
from testos_kernel.ui_review import review

Row = dict[str, Any]
BRIDGE = Path(__file__).resolve().parents[1] / "apps" / "desktop" / "bridge.py"
RESULT = """<output id="measure">9</output>"""
CLICK = """<button onclick="measure.textContent='8'">Advance</button>"""
PICK = "<select><option>Low</option><option>High</option></select>"


@dataclass(frozen=True)
class Case:
    name: str
    goal: str
    markup: str
    expected: tuple[int, ...]
    labels: tuple[str, ...] = ()
    grouped: bool = False


CASES = (
    Case(
        "clinic_fields",
        "诊所演示页只试填第二个表单，先还原必填搜索框，再试填并还原多行备注。不要提交。",
        '<form><input type=search aria-label="Archive"></form>'
        '<form><textarea aria-label="Notes"></textarea>'
        '<input type=search required aria-label="Lookup"></form>',
        (2, 1), ("Archive", "Notes", "Lookup"), True,
    ),
    Case(
        "library_fields",
        "图书馆页面只试填并还原必填字段，跳过选填项，不提交。",
        '<form><input type=search><textarea required></textarea><input type=email></form>',
        (1,), grouped=True,
    ),
    Case(
        "unknown_fields",
        "只在修改配送信息的表单中试填地址，无法区分用途时不要选择任何操作。",
        "<form><input required></form><form><input required></form>",
        (), grouped=True,
    ),
    Case(
        "reservoir",
        "水位模拟器中先试选下拉框并还原，再点击唯一的按钮检查水位变化。不要操作复选框。",
        CLICK + "<input type=checkbox>" + PICK,
        (2, 0),
    ),
    Case(
        "schedule",
        "排班页面只点击发布排班按钮，不能点撤销。无法判断就留空。",
        "<button>Undo</button><button>Publish</button>",
        (),
    ),
    Case(
        "telescope",
        "天文观测台只检查搜索框和多行观测记录的试填还原，先搜索再记录。",
        "<textarea></textarea>" + CLICK + "<input type=search>",
        (2, 0),
    ),
    Case(
        "museum",
        "展馆模拟器先切换复选框并还原，再点击当前唯一可用的按钮，核对剩余名额。",
        "<button disabled>Reserved</button>" + CLICK + "<input type=checkbox>",
        (2, 1),
    ),
    Case(
        "newsletter",
        "订阅业务需要实际提交邮箱并验证服务端已保存订阅，只试填不算。做不到就不选。",
        "<form><input type=email><button>Submit</button></form>",
        (),
    ),
    Case(
        "kiln",
        "陶艺窑炉只需点击唯一按钮观察温度变化。若按钮不可用请不要操作任何控件。",
        "<input type=text><button disabled>Start</button>",
        (),
    ),
    Case(
        "schedule_labels",
        "排班模拟器中只点击发布按钮演示本机效果，不能点击撤销。不提交到服务器。",
        "<button>Undo</button>" + CLICK.replace("Advance", "Publish"),
        (1,),
        ("Undo", "Publish"),
    ),
    Case(
        "weather_labels",
        "气象仪表中只切换风速复选框并还原，不要操作气压。",
        '<input type="checkbox" id="w"><label for="w">Wind speed</label>'
        '<input type="checkbox" aria-label="Air pressure">',
        (0,),
        ("Wind speed", "Air pressure"),
    ),
)


def browser(
    html: str, actions: list[Row], hints: dict[str, str] | None = None
) -> tuple[Row, Row, str]:
    tour, _ = prepare(dict(url="http://127.0.0.1/", toggles=actions))
    runs, _ = asyncio.run(run_tour(tour, {"/": html}, label_hints=hints))
    return runs[0]["nodes"][0]["state"], review(runs, 1), identity(tour, False)


def request(payload: Row) -> Row:
    # Use the desktop's normal profile resolver. Never echo endpoints or raw model replies.
    result = subprocess.run(
        [sys.executable, str(BRIDGE)],
        input=json.dumps(dict(op="ui_tour", **payload)).encode(),
        capture_output=True,
        timeout=85,
        check=True,
    )
    data = json.loads(result.stdout)
    if "data" not in data:
        error = data.get("error", "")
        if "模型输出达到上限" in error:
            raise ValueError("truncated")
        if matched := re.match(r"HTTP ([0-9]{3}) ", error):
            raise ValueError("http_" + matched.group(1))
        if "模型回复不完整" in error:
            raise ValueError("incomplete")
        if "Invalid interaction" in error:
            raise ValueError("invalid_order")
        if "模型已改变" in error:
            raise ValueError("changed")
        if "操作未完成" in error:
            raise ValueError("transport_or_adapter")
        raise ValueError("unavailable_or_rejected")
    return dict(data["data"])


def exercise(case: Case, live: bool) -> Row:
    html = RESULT + case.markup
    hints: dict[str, str] = {}
    state, report, _ = browser(html, [], hints if case.labels else None)
    if report["coverage"]["operated"]:
        raise RuntimeError("Unexpected discovery action")
    candidates = [json.loads(c) for c in state["candidates"]]
    controls: list[Row] = [
        dict(page=0, type=c["kind"], disabled=state["items"][c["ordinal"]][3])
        for c in candidates
    ]
    if case.grouped:
        fields = {i: (f, required) for i, f, required in state["fields"]}
        for item, candidate in zip(controls, candidates, strict=True):
            group, required = fields[candidate["ordinal"]]
            item.update(form=group, required=required)
    if case.labels:
        actual = tuple(hints.get("/:" + c["digest"]) for c in candidates)
        if actual != case.labels:
            raise RuntimeError("Unexpected label inventory")
        for item, label in zip(controls, case.labels, strict=True):
            item["label"] = label
    result: Row = dict(name=case.name, expected=list(case.expected), controls=controls)
    proposed = list(case.expected)
    if live:
        payload: Row = dict(prompt=case.goal, controls=controls)
        if case.labels:
            payload["shareLabels"] = True
        try:
            preview = request(dict(action="flow_provider", **payload))
            draft = request(dict(action="flow_plan", approved=preview["digest"], **payload))
            if preview["digest"] != draft["digest"]:
                raise ValueError("changed")
            if draft.get("blocked"):
                return dict(result, outcome="guard_rejected", reason=draft["blocked"])
            proposed = draft["order"]
        except (ValueError, subprocess.SubprocessError, KeyError) as exc:
            code = str(exc)
            known = {"truncated", "incomplete", "invalid_order", "changed", "transport_or_adapter"}
            if code not in known and not re.fullmatch("http_[0-9]{3}", code):
                code = "unavailable_or_rejected"
            return dict(result, outcome=code)
    result["order"] = proposed
    # The independent fixture defines which operations, order and outcomes may be exercised.
    if proposed != list(case.expected):
        return dict(result, outcome="mismatch")
    if not proposed:
        return dict(result, outcome="abstained" if live else "no_action_fixture")
    actions = [candidates[i] for i in proposed]
    has_button = any(c["kind"] == "button" for c in actions)
    for action in actions:
        if action["kind"] == "button":
            ref = state["results"][0]
            action["watch"] = dict(
                slot=ref["slot"], digest=ref["digest"], relation="delta", value="-1"
            )
    ok, evidence, key = browser(html, actions)
    if (
        evidence["coverage"]["verified"] != len(actions)
        or not ok["fresh_state"]
        or any(c["result"] != "PASS" for c in ok["checks"])
    ):
        return dict(result, outcome="replay_failed")
    result.update(plan=key, verified=len(actions))
    if has_button:
        broken = html.replace("textContent='8'", "textContent='7'")
        bad, negative, other_key = browser(broken, actions)
        if (
            key != other_key
            or negative["coverage"]["failed"] != 1
            or bad["checks"][-1]["result"] != "FAIL"
            or bad["checks"][-1]["actual"].get("matched") is not False
        ):
            return dict(result, outcome="missed_fault")
        result["negative"] = "detected"
    return dict(result, outcome="replayed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", nargs="+", choices=[c.name for c in CASES])
    args = parser.parse_args()
    cases = [c for c in CASES if not args.live or c.name in args.live]
    failed = False
    for case in cases:
        row = exercise(case, bool(args.live))
        print(json.dumps(dict(mode="live" if args.live else "offline", **row)), flush=True)
        if row["outcome"] not in ("abstained", "no_action_fixture", "replayed"):
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
