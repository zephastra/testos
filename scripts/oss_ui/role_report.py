"""Compare the paired local role trials without reopening either application."""

import json
import sys
from collections import Counter
from html import escape
from pathlib import Path

from testos_cli.ui_map import changes, load_map


def compare(first, second, case):
    original = first / case
    replay = second / case
    records = json.loads((original / "index.json").read_bytes())
    latest = json.loads((replay / "index.json").read_bytes())
    diffs = []
    for a, b in zip(records, latest, strict=True):
        for row, base in ((a, original), (b, replay)):
            folder = base / row["id"]
            assert folder.resolve().parent == base and (folder / "report.html").is_file()
            assert not row["contacts"]["unexpected"]
        before, raw = load_map(original / a["id"], a["sha"])
        plan, data = load_map(replay / b["id"], b["sha"])
        assert b["prior"] == a["id"] and before == plan and data["plan_hash"] == raw["plan_hash"]
        for page in data["runs"][0]["nodes"]:
            assert plan.pages[page["page"]] in plan.session.routes
        diffs.append(
            dict(
                prior=a["id"],
                current=b["id"],
                same_counts=raw["coverage"] == data["coverage"],
                delta=changes(plan, data, before, raw),
            )
        )
    session = data["runs"][0]["session"]
    counts = data["coverage"]
    if case.endswith("expiry"):
        assert session["failure"] == "session_access_lost"
        assert counts["operated"] == 0 and counts["loaded"] == 1 and data["status"] == "INCOMPLETE"
    else:
        assert counts["loaded"] == len(plan.session.routes) and not session["failure"]
    checks = [c for n in data["runs"][0]["nodes"] for c in n["state"].get("checks", [])]
    decisions = Counter(c["result"] for c in checks)
    assert decisions["FAIL"] + decisions["PASS"] == counts["verified"]
    return dict(
        role=plan.session.role,
        scope=len(plan.session.routes),
        history=diffs,
        status=data["status"],
        decision=dict(decisions),
        coverage=counts,
        changes=[c["control_delta"] for c in checks if "control_delta" in c],
        contacts=latest[-1]["contacts"],
    )


def build(first, second):
    assert first.parent == second.parent and first != second
    cases = {}
    parts = []
    for app in ("sqlite", "trac"):
        for mode in ("reader-normal", "analyst-normal", "reader-expiry"):
            case = app + "-" + mode
            result = compare(first, second, case)
            cases[case] = result
            cov = result["coverage"]
            c = Counter(result["decision"])
            path = escape(
                second.name + "/" + case + "/" + result["history"][-1]["current"] + "/report.html"
            )
            title = "sqlite-web" if app == "sqlite" else "Trac"
            who = "只读角色" if result["role"] == "reader" else "分析角色"
            if mode.endswith("expiry"):
                who += " · 会话中断"
            note = "".join(
                f"选项未保持，页面控件变化 {n:+d}。原检查失败，需复核实际用途。"
                for n in result["changes"]
            )
            if mode.endswith("expiry"):
                note = "第二页拒绝访问，停止巡检。"
            parts.append(f"""<article><header><strong>{title} · {who}</strong>
            <a href="{path}">查看报告 ↗</a></header><p>{escape(result["status"])}</p>
            <section><span>加载 / 角色范围<b>{cov["loaded"]} / {result["scope"]}</b></span>
            <span>已操作<b>{cov["operated"]}</b></span><span>通过<b>{c["PASS"]}</b></span>
            <span>失败<b>{c["FAIL"]}</b></span><span>未核实<b>{c["UNTESTED"]}</b></span>
            </section>{escape(note)}</article>""")
    pairs = [h for v in cases.values() for h in v["history"]]
    ok = sum(v["same_counts"] for v in pairs)
    html = """<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy"
          content="default-src 'none';style-src 'unsafe-inline'">
    <title>TestOS · 角色会话与页面覆盖</title>
    <style>*{box-sizing:border-box}body{max-width:940px;margin:4vh auto;padding:0 5%;
    font:16px/1.75 system-ui;background:#09111e;color:#c9d8ed}
    h1,strong{color:#f0f4ff}h1{font-size:clamp(23px,4vw,34px)}
    a,b,small{color:#69e7ce}small{letter-spacing:2px}b{display:block;font-size:24px}
    header{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}
    article{border:1px solid #263852;border-radius:14px;background:#101e32;
    margin:16px auto;padding:21px}section{display:grid;gap:12px;margin:12px 0;
    grid-template-columns:repeat(auto-fit,minmax(110px,1fr))}
    p{color:#ffce88;margin:6px 0}a{text-underline-offset:4px}</style>
    <small>TESTOS / W4　·　LOCAL</small><h1>登录后，两个角色分别测到了什么？</h1>
    仅限隔离应用与适配器预设的角色范围。同一路径可由两个角色分别访问。
    已加载不代表完成业务验证。未核实只统计本次操作计划内的动作。
    以下展示同计划复测，未将首轮重复计入。</html>"""
    html = html.removesuffix("</html>") + "".join(parts)
    html += f"""<a href="role-comparison.json">查看计划与历史差异</a>
    · {ok} / {len(pairs)} 对同计划的覆盖计数一致。
    身份来自受控适配器，本次结果不能批准客户系统上线。</html>"""
    (second.parent / "index.html").write_text(html, encoding="utf-8")
    (second.parent / "role-comparison.json").write_text(json.dumps(cases, indent=2))
    print(
        len(pairs),
        "pairs",
        ok,
        "same counts",
        sum(v["contacts"]["unexpected"] for v in cases.values()),
        "unexpected",
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    build(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
