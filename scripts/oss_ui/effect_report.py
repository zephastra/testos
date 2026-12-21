"""Read back the local command and form pilots. No browser, adapter or model calls."""

import json
import sys
from collections import Counter
from html import escape
from pathlib import Path

from testos_cli.form_check import read_result
from testos_cli.project_history import home
from testos_cli.ui_map import load_map

STYLE = """
:root{color-scheme:dark;font:15px/1.7 "Segoe UI","Microsoft YaHei",sans-serif;
background:#0b101a;color:#dbe3f5;--muted:#9daec7;--line:#27334a;--accent:#74e3c3}
body{margin:0 auto;max-width:1060px;padding:clamp(18px,4vw,64px)}
h1,h2,h3,p{margin:0}h1{font-size:clamp(25px,4vw,38px);letter-spacing:-.03em}
h2{font-size:21px;margin-top:36px}p,small{color:var(--muted)}
b{color:var(--accent)}a{color:#b4c7ff;text-underline-offset:4px}
header{font:600 12px monospace;letter-spacing:.12em;color:var(--accent);margin-bottom:12px}
section{margin:16px 0;padding:20px;border:1px solid var(--line);border-radius:15px;
background:#121b2b}section strong{font-size:20px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));gap:10px;
margin:16px 0}.grid div{padding:14px 16px;background:#1b263c;border-radius:10px}
.grid strong{display:block;font:600 26px/1.4 monospace}
article{display:grid;grid-template-columns:1fr 2fr auto;gap:12px;align-items:center;
border-bottom:1px solid var(--line);padding:13px 0}article:last-child{border-bottom:none}
em{font:600 13px monospace;color:var(--accent)}.bad{color:#ff9e98}.gap{color:#f6c572}
code{font-family:monospace}footer{margin:26px 0;color:var(--muted)}
@media(max-width:660px){article{grid-template-columns:1fr auto;gap:4px}
article p{grid-column:1/-1;grid-row:2}section{padding:14px}}
"""
LABELS = {
    "old_view": "汇总页仍显示旧数值",
    "swap": "总数正确，两条原记录的值互换",
    "lost_view": "提交后缺少汇总页读数",
    "ambiguous": "汇总入口重复",
    "wrong_link": "表单入口指向未批准的地址",
    "dirty_get": "只读查询修改了副本",
    "none": "修正汇总页后复测",
    "wrong": "浏览器发出的数值与填写值不符",
    "repeat": "浏览器重复尝试提交",
    "stale": "表单页仍显示旧值",
}
RECOVERY = {"RESTORED": "已恢复", "UNCHANGED": "未变化", "FAILED": "恢复失败", "NOT_RUN": "未恢复"}


def line(title, label, text, link):
    style = "bad" if label in ("BLOCK", "FAIL") else "gap" if label == "INCONCLUSIVE" else ""
    return (
        f'<article><a href="{escape(link)}">{escape(title)}</a>'
        f'<p>{escape(text)}</p><em class="{style}">{escape(label)}</em></article>'
    )


def render(trac, native, clients):
    root = trac.parent
    assert native.parent == clients.parent == root
    records = json.loads((trac / "index.json").read_bytes())
    commands = []
    for case, title, note in (
        ("persistence", "普通选择", "选择后发生复位，原检查仍保留"),
        ("wrong_target", "指定错误目标", "页面增加了控件，但未出现要求的字段"),
        ("command", "核对实际命令", "新增唯一可用的抄送输入框，下拉框复位"),
        ("repeat", "相同计划复测", "独立重新加载后核对初始状态"),
    ):
        row = records[case]
        folder = trac / row["id"]
        assert folder.resolve().parent == trac and (folder / "report.html").is_file()
        plan, data = load_map(folder, row["sha"])
        assert not data["gaps"] and row["plan"] == data["plan_hash"]
        assert not row["requests"]["unexpected"] and len(plan.toggles) == 1
        [check] = data["runs"][0]["nodes"][0]["state"]["checks"]
        assert check["result"] == ("FAIL" if case in ("persistence", "wrong_target") else "PASS")
        if case == "persistence":
            assert check["control_delta"] == 3
        else:
            assert check["expected"]["effect"]["target"] == (
                "0_description" if case == "wrong_target" else "0_cc"
            )
        link = (folder / "report.html").relative_to(root).as_posix()
        commands.append(line(title, check["result"], note, link))
    assert records["command"]["plan"] == records["repeat"]["plan"]
    sections = []
    counts = Counter()
    first = None
    for project in (native, clients):
        trials = json.loads((project / "index.json").read_bytes())
        assert len(trials) == (7 if project == native else 12)
        for row in trials:
            item = read_result(project, row["id"], row["sha"])
            assert item["format"] == "local-form/3" and item["result"] == row["result"]
            proof = item["evidence"]
            result = item["result"]
            case = row["fault"]
            if case == "old_view":
                first = item
            title = {"vue": "Vue", "react": "React", "native": "原生表单"}[
                row.get("framework", "native")
            ]
            if case == "fixed":
                label = LABELS[row["case"]] + " · 修正后复测"
            else:
                label = LABELS[case]
            file = home(project) / "form-checks" / item["id"] / "report.json"
            link = file.relative_to(root).as_posix()
            state = proof["recovery"]
            counts[state] += 1
            counts[result["gate"]] += 1
            counts["runs"] += 1
            counts["retests"] += int(bool(item["original"]) and result["gate"] == "PASS")
            action = "已派发一次" if proof.get("posts") == 1 else "未派发写入"
            sections.append(
                line(
                    title + " · " + item["id"][:8],
                    result["gate"],
                    label + " · " + action + " · " + RECOVERY[state],
                    link,
                )
            )
    assert first and first["result"]["checks"]["after.result_page"] == "BLOCK"
    observed = first["evidence"]["after"]
    actual = observed["result_page"]
    expected = first["scope"]["after"]["total"]
    boxes = [
        ("预期合计", expected),
        ("表单页", observed["ui"]),
        ("接口", observed["api"]),
        ("数据库", observed["database"]["total"]),
        ("汇总页", actual),
    ]
    grid = "".join(f"<div><small>{k}</small><strong>{v}</strong></div>" for k, v in boxes)
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>TestOS · 控件效果与跨页核验</title><style>{STYLE}</style>
    <header>TESTOS　/　LOCAL VERIFICATION</header><h1>保存成功，另一页更新了吗？</h1>
    <p>本机隔离验证 · 点击每行左侧查看原始证据。表单故障为人为植入。</p>
    <section><strong>一次合成新增的四处读数</strong><div class="grid">{grid}</div>
    <span class="bad">汇总页仍显示 {actual}，与预期 {expected} 不符。</span>
    该次提交返回 {first["evidence"]["response"]}，核对后恢复了数据库副本。</section>
    <h2>01　下拉框的两种用途</h2>
    <p>Trac 1.6 的实际筛选器。前两项用作反例。更换判据后单独立项，不修改原结论。</p>
    <section>{"".join(commands)}</section>
    <h2>02　跨页流程与恢复</h2>
    <p>入口 → 表单 → 受控提交 → 重新进入表单与汇总页 → 接口和数据库核对 → 恢复</p>
    <section><b>{counts["runs"]} 次试验</b>　{counts["BLOCK"]} 次阻断
    {counts["INCONCLUSIVE"]} 次证据不足
   　{counts["retests"]} 次关联复测通过<p>数据库副本 · {counts["RESTORED"]} 次恢复，
    {counts["UNCHANGED"]} 次未变化，{counts["FAILED"] + counts["NOT_RUN"]} 次未核实恢复</p>
    {"".join(sections)}</section>
    <footer>仅覆盖已批准的本机计划。未运行客户系统，未验证生产权限，未做发布决定。</footer></html>"""


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    a, b, c = [Path(s).resolve() for s in sys.argv[1:]]
    report = render(a, b, c)
    (a.parent / "index.html").write_text(report, encoding="utf8")
