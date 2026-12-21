"""Check the W4 open source comparison and generate an offline index without editing any run."""

import json
import sys
from html import escape
from pathlib import Path

from compare import NAMES
from testos_cli.ui_map import changes, load_map, summary
from testos_cli.ui_report import render


def read(path):
    return json.loads(path.read_bytes())


def inspect(home):
    groups = ["before", "after", "guided", "focused"]
    report = {}
    for name in NAMES:
        stages = {}
        for batch in groups:
            src = home / batch / name
            info = read(src / "index.json")
            assert info["name"] == name
            stages[batch] = []
            for entry in info["runs"]:
                folder = src / entry["id"]
                assert (
                    folder.resolve().parent == src
                    and folder.parent == src
                    and (folder / "report.html").is_file()
                )
                plan, data = load_map(folder, entry["sha"])
                assert entry["plan_hash"] == data["plan_hash"]
                for key, value in summary(data).items():
                    if key in entry:
                        assert value == entry[key]
                assert set(plan.pages) <= set(info["reference"])
                assert set(plan.assets) <= set(
                    stages["before"][0][0]["assets"] if stages["before"] else info["assets"]
                ) | ({"/chrome/common/extlink.gif"} if name == "trac" else set())
                assert all(getattr(t, "expect", None) == "restore" for t in plan.toggles)
                stages[batch].append((info, entry, plan, data))
                if batch == "focused" and entry == info["runs"][-1]:
                    (home / f"{name}-review.html").write_text(render(data), encoding="utf-8")
        pairs = []
        for prev, current in (("before", "after"), ("guided", "focused")):
            matches = []
            for _, row, plan, data in stages[current]:
                for _, old, former, previous in stages[prev]:
                    if old["plan_hash"] == row["plan_hash"]:
                        assert former == plan
                        delta = changes(plan, data, former, previous)
                        matches.append(
                            dict(
                                prior=old["id"],
                                current=row["id"],
                                same_coverage=old["coverage"] == row["coverage"],
                                delta=delta,
                            )
                        )
            assert matches and matches[-1]["current"] == stages[current][-1][1]["id"]
            if prev == "before":
                assert len(matches) == len(stages[prev]) == len(stages[current])
            pairs.extend(matches)
        first = stages["before"][0][0]
        last, row, plan, data = stages["focused"][-1]
        assert set(first["reference"]) == set(last["reference"])
        assert row["visited"] and set(row["visited"]) == set(first["reference"])
        assert not any(review["mode"] == "reference" for review in last["reviews"])
        assert stages["focused"][0][2].pages == list(first["reference"])[:1]
        detail = dict(
            pairs=pairs,
            setup_s=round(
                first["startup_s"]
                + first["inventory_s"]
                + sum(r["elapsed"] for r in first["runs"]),
                2,
            ),
            views=row["coverage"],
            inventory=row["inventory"],
            reviews=len(last["reviews"]),
            archives=sum(map(len, stages.values())),
            status=row["status"],
            links={k: [r["id"] for _, r, _, _ in v] for k, v in stages.items()},
        )
        report[name] = detail
        print(
            name,
            detail["archives"],
            "matched",
            len(pairs),
            "identical coverage",
            sum(r["same_coverage"] for r in pairs),
            pairs[-1]["delta"],
        )
    (home / "comparison.json").write_text(json.dumps(report, indent=2))
    return report


def publish(home):
    report = inspect(home)
    crud = read(home / "crud3" / "index.json")
    control = read(home / "control2" / "index.json")
    assert [r["complete"] for r in crud] == [True, False, True]
    assert all(r["verified"] and not r["denied"] and r["recovery"] == "RESTORED" for r in crud)
    assert all(s["page_matches"] and s["storage_matches"] for r in crud for s in r["steps"])
    assert sum(len(r["posts"]) for r in crud) == 7
    labels = {"sqlite": "sqlite-web", "trac": "Trac", "white": "Excalidraw"}
    rows = ""
    for name, d in report.items():
        view = d["views"]
        links = "".join(
            f'<a href="{stage}/{name}/{d["links"][stage][-1]}/report.html">{label}</a>'
            for stage, label in (
                ("before", "初测"),
                ("after", "等范围复测"),
                ("guided", "调试"),
                ("focused", "最终归档"),
            )
        )
        rows += f"""<article><header><h2>{labels[name]}</h2>
        <code>{escape(d["status"])}</code></header>
        <section><div>登记页面加载<b>{view["loaded"]} / {view["registered"]}</b></div>
        <div>已发现控件<b>{view["discovered"]}</b></div><div>实际操作<b>{view["operated"]}</b></div>
        <div>检查通过<b>{view["verified"] - view["failed"]}</b></div>
        <div>检查失败<b>{view["failed"]}</b></div></section>
        <p>首次基线 {d["setup_s"]:.2f} 秒　·　最终范围审核 {d["reviews"]} 轮　·
        已读回 {d["archives"]} 份记录</p>
        <footer><a href="{name}-review.html">查看诊断</a>{links}</footer></article>"""
    drift = sum(
        x.get("same_body") is False and x.get("same_surface") is True for x in control.values()
    )
    html = """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>TestOS · 陌生应用本机验证</title><style>
*{box-sizing:border-box}body{margin:0 auto;color:#ccd6e7;background:#0b1019;font:15px/1.8 system-ui;
max-width:1030px;padding:44px 5%}strong,b,a{color:#63e7c7}h1,h2{margin:6px 0;color:#fafafa}
h1{font-size:clamp(24px,4vw,35px)}small{letter-spacing:2px;color:#acbafe}
article{background:#111b2b;border:1px solid #273449;padding:22px;border-radius:16px;margin:16px 0}
header,footer{display:flex;gap:14px;align-items:center;flex-wrap:wrap}header{justify-content:space-between}
code{color:#eac788}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:12px;
padding:14px 0;border-block:1px solid #33405a;margin-top:10px}
b{display:block;font:600 24px system-ui}
a{text-underline-offset:4px}p{color:#adbad0}footer{font-size:14px}</style>
<small>TESTOS　 /　 PHASE 4　 /　 LOCAL</small><h1>从入口到页面，哪些操作真的测过？</h1>
只统计预先登记的本机页面。控件按页面计数，包含重复和隐藏元素。资源及路径由适配器按已核对清单筛选，未授权外部资源。
OBSERVED 表示已观察，INCOMPLETE 表示证据不全。两者均不批准发布。"""
    html += "<p>通过数按已核对减去失败数计算，执行后证据不全的动作仍计为未验证。</p>"
    html += (
        rows
        + f"""<h2>如何理解这些结果</h2>
<p>初测时间含启动、参照清单核对及基线巡检，未计依赖下载和编写适配器。
审核轮数是自动筛选的批次，包含拒绝批次，不能代表真人操作次数。
Trac 调试阶段使用随包标志并补入本地图片，和初测分开比较。</p>
<p>Trac 对照中，{drift} 个页面在未操作时正文已变化，控件结构与状态仍相同。
筛选框复位时增加了 {control["filter"]["new_controls"]} 个控件，需按实际用途复核。
Excalidraw 的画布元素可被识别，画布内部操作未验证。</p>
<p>独立 sqlite-web 适配器完成两次增删改查和一次新增后中断，共 7 次写入。
每步核对页面和数据库，三轮均已还原。这项结果不计入自动探索。</p>
<footer><a href="comparison.json">逐轮对照</a><a href="control2/index.json">无操作与筛选框对照</a>
<a href="crud3/index.json">写入与恢复</a></footer></html>"""
    )
    (home / "index.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    publish(Path(sys.argv[1]).resolve())
