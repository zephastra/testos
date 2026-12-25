"""Opt-in synthetic planning probe. No targets, files, logs or user goal text."""

import argparse
import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

from testos_cli import ui_vision

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "apps" / "desktop"))

ui = "我要检查一个虚构的网页，还没有确定要检查什么，请追问。"
cases = [
    (ui, ["ui"], None),
    (ui + "\n检查布局遮挡和文字截断，同时覆盖手机视口。", ["ui"], None),
    ("虚构项目只有源文件，没有测试文件。请检查代码语法并指出覆盖不足。", ["suite"], None),
    ("虚构服务需要做性能测试，负载和延迟目标还没定，请追问。", ["performance"], None),
    ("虚构项目要求积分超过十点才达标，请针对源码做业务逻辑边界测试。", ["suite"], None),
    ("复测上次失败的已批准回归场景，按原范围重放。", ["regression"], None),
    (
        "保留当前步骤，增加手机和深色检查。",
        ["ui"],
        {"steps": ["ui"], "nodes": [{"after": [], "mobile": False, "dark": False}]},
    ),
    (
        "保留当前检查，在它成功后再运行代码测试。",
        ["ui", "suite"],
        {"steps": ["ui"], "nodes": [{"after": [], "mobile": True, "dark": True}]},
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--recheck", choices=["initial", "repeat"])
    args = parser.parse_args()
    if not args.live:
        return
    import local_models
    from bridge import history_file

    out = root / "work" / "agent49-model"
    if args.recheck:
        out = root / "work" / "agent50-model" / args.recheck
    out.mkdir(parents=True, exist_ok=True)
    folder = history_file().parent
    active = local_models.profiles({"op": "models"}, folder)["active"]
    provider = local_models.profiles({"op": "assistant", "id": active}, folder)
    original = ui_vision._request
    failed = False
    for i, (prompt, kinds, graph) in enumerate(cases, 1):
        if args.recheck and i not in (4, 7):
            continue
        if args.recheck == "repeat":
            prompt = (
                "为假想的查询接口制定压测方案，目前没有并发上限，也没有响应时间指标。"
                if i == 4
                else "给这一个网页检查补上窄屏和暗色主题，沿用现有页面。"
            )
        marker = out / f"{i}.call"
        if marker.exists():
            raise SystemExit("Already attempted. No retry.")
        req = {"action": "flow_provider", "guided": True, "prompt": prompt}
        if graph:
            req["graph"] = graph
        token = ui_vision.vision(out, req, provider)["digest"]

        def once(*params, marker=marker):
            marker.touch(exist_ok=False)
            return original(*params)

        try:
            with patch.object(ui_vision, "_request", once):
                draft = ui_vision.vision(
                    out, dict(req, action="flow_plan", approved=token), provider
                )
            nodes = draft.get("nodes", [])
            questions = len(draft.get("questions", []))
            ok = draft["steps"] == kinds
            if i in (1, 4):
                ok = ok and questions > 0
            if args.recheck and i == 4:
                asked = " ".join(draft.get("questions", []))
                ok = ok and bool(
                    re.search("并发|负载|压力|请求量|吞吐|用户数|QPS|RPS", asked, re.I)
                )
                ok = ok and bool(re.search("响应|延迟|耗时|P95|P99", asked, re.I))
            if i in (2, 7):
                ok = ok and bool(nodes and nodes[0].get("mobile"))
            if i == 7:
                ok = ok and bool(nodes and nodes[0].get("dark"))
            if i == 8:
                ok = ok and len(nodes) == 2 and nodes[1]["after"] == [0]
            record = dict(
                ok=ok,
                steps=draft["steps"],
                nodes=nodes,
                questions=questions,
                gaps=len(draft["gaps"]),
            )
        except Exception as exc:
            record = dict(ok=False, error=type(exc).__name__)
            if isinstance(exc, ValueError) and str(exc) in {
                "Invalid clarification questions",
                "Invalid workflow dependency or view",
                "Unexpected workflow fields",
                "Unexpected node settings",
                "Invalid workflow node count",
                "模型没有返回有效的测试步骤",
                "模型回复不完整",
                "模型输出达到上限，请缩短需求或改用手动步骤",
            }:
                record["category"] = str(exc)
        failed |= not record["ok"]
        print(i, json.dumps(record), flush=True)
        (out / f"{i}.json").write_text(json.dumps(record), encoding="utf8")
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
