"""Evidence-based review of local UI observations. No release decision."""

from typing import Any

from .ui_map import state_map

Record = dict[str, Any]
RULESET = "ui-1"
RULES = {
    "UI-001": "页面可能无内容",
    "UI-002": "未处理脚本异常",
    "UI-003": "资源或传输异常",
    "UI-004": "导航或采集未完成",
    "UI-005": "控件中心被遮挡",
    "UI-006": "控件超出横向视口",
    "UI-007": "文字可能截断",
    "UI-008": "文档横向溢出",
    "UI-009": "展开或收起未达到确认预期",
    "UI-010": "原生弹窗按 Escape 后未关闭",
    "UI-011": "图片未正常解码",
    "UI-012": "可访问性规则未通过",
    "UI-013": "两次采样均有可见加载标记",
    "UI-014": "仅窄屏溢出",
    "UI-015": "视觉变化待确认",
    "UI-016": "试填、切换或还原未达到预期",
    "UI-017": "点击次数、页面变化或按钮状态未达到预期",
    "CONSOLE": "控制台错误",
}
METHODS = {
    "summary": "确认初始折叠，展开后可见，再收起并恢复",
    "a": "确认目标在授权路径内，验证可达性",
    "input": "根据类型确认空值、边界和合法值",
    "select": "确认默认选项、切换和恢复",
    "textarea": "确认长度边界、换行与持久化",
    "button": "确认副作用和业务结果后再点击",
}


def review(runs: list[Record], pages: int) -> Record:
    findings: list[Record] = []
    gaps: list[Record] = []
    cases: list[Record] = []
    totals = {
        "registered": pages * len(runs),
        "loaded": 0,
        "discovered": 0,
        "operated": 0,
        "verified": 0,
        "failed": 0,
    }
    desktop = {}
    for run in runs:
        for n in run["nodes"]:
            if "-desktop-" in run["profile"] and not n["gaps"]:
                desktop[n["key"]] = n["metrics"].get("overflow_px")
    for run in runs:
        session = run.get("session")
        if session and session["failure"]:
            gaps.append({"key": run["profile"], "reason": session["failure"]})
        for page in run["unreached"]:
            gaps.append({"key": run["profile"], "reason": f"unreached:p{page}"})
        if run.get("unavailable"):
            gaps.append({"key": run["profile"], "reason": "browser_or_run_unavailable"})
        for node in run["nodes"]:
            key = node["key"]
            m = node["metrics"]
            c = node["counts"]
            state = node["state"]
            totals["loaded"] += int(node["navigation"] == "loaded")
            totals["discovered"] += state.get("total", 0)
            totals["operated"] += node["actions_executed"]
            totals["verified"] += node["assertions_verified"]
            totals["failed"] += sum(x["result"] == "FAIL" for x in state.get("checks", []))
            for reason in node["gaps"]:
                gap: Record = {"key": key, "reason": reason}
                resources = node.get("blocked_resources", {}).get(reason)
                if resources:
                    gap["resources"] = resources
                gaps.append(gap)
            checks = {x["id"]: x for x in state.get("checks", [])}
            for i, (tag, identifier, _link, disabled, opened) in enumerate(state.get("items", [])):
                check = checks.get(identifier, {})
                cases.append(
                    {
                        "key": key,
                        "ordinal": i,
                        "control": tag,
                        "method": "选择命令并核对新增字段、选项复位及重新加载"
                        if check.get("expected", {}).get("state") == "command"
                        else "切换单选项并复原"
                        if check.get("kind") == "radio"
                        else "核对日期或时间约束并复原"
                        if check.get("kind") in ("date", "time")
                        else "切换选项卡并恢复选择"
                        if check.get("kind") == "tab"
                        else "拖动滑块并核对恢复"
                        if check.get("kind") == "range"
                        else "验证原生输入边界并还原"
                        if check.get("kind") in ("length", "number", "pattern", "stepped")
                        else "点击后核对已登记目标与页面状态"
                        if check.get("kind") == "link"
                        else "键盘激活并核对页内锚点"
                        if check.get("kind") == "fragment"
                        else "展开再关闭面板"
                        if check.get("kind") == "panel"
                        else "核对弹窗出现及 Escape 关闭"
                        if check.get("kind") == "dialog_open"
                        else "切换按下状态并复原"
                        if check.get("kind") == "pressed"
                        else "折叠导航并核对重新展开"
                        if check.get("kind") == "nav_toggle"
                        else "展开并关闭菜单，仅记录可见链接"
                        if check.get("kind") == "icon_menu"
                        else "核对获准的逐步状态循环"
                        if check.get("kind") == "cycle"
                        else "多选并还原原有选择"
                        if check.get("kind") == "multi"
                        else "悬停显示提示并移出复原"
                        if check.get("kind") == "hover"
                        else "滚动文本区域并返回顶部"
                        if check.get("kind") == "scroll"
                        else "选择内存中的合成文件再清空"
                        if check.get("kind") == "upload"
                        else "点击并检查已确认的状态变化"
                        if check.get("kind") == "button"
                        else "用合成值试填或切换后恢复初始状态"
                        if "expected" in check
                        else "打开指定对话框并按 Escape 关闭"
                        if check.get("kind") == "dialog"
                        else "展开后收起并确认状态恢复"
                        if check.get("kind") == "aria"
                        else METHODS.get(tag, "确认可见状态与交互预期"),
                        "risk": "approved_exercise"
                        if "expected" in check
                        else "approved_toggle"
                        if check
                        else "needs_confirmation",
                        "result": check.get("result", "UNTESTED"),
                        "reason": (
                            "disabled"
                            if disabled
                            else "precondition"
                            if opened
                            else "approval_or_oracle_required"
                        )
                        if not check
                        else check.get("reason", check.get("result")),
                    }
                )
            measures = {
                "UI-001": int(state.get("blank", False)),
                "UI-002": c.get("page_error", 0),
                "UI-003": c.get("http_error", 0) + c.get("transport_error", 0),
                "UI-004": int(node["navigation"] != "loaded"),
                "UI-005": m.get("covered_centers", 0),
                "UI-006": state.get("outside", 0),
                "UI-007": state.get("clipped", 0),
                "UI-008": m.get("overflow_px", 0),
                "UI-009": sum(
                    x["result"] == "FAIL"
                    and "expected" not in x
                    and not (x.get("kind") == "dialog" and x.get("opened"))
                    for x in checks.values()
                ),
                "UI-010": sum(
                    x.get("kind") == "dialog" and x.get("closed") is False for x in checks.values()
                ),
                "UI-013": state.get("busy_after_800ms", 0),
                "UI-011": m.get("broken_images", 0),
                "UI-012": sum(v for _, v in state.get("axe", {}).get("violations", [])),
                "UI-014": int(
                    not node["gaps"]
                    and bool(m.get("overflow_px"))
                    and "-mobile-" in key
                    and desktop.get(key.replace("-mobile-", "-desktop-")) == 0
                ),
                "UI-015": node.get("visual", {}).get("pixels", 0),
                "UI-016": sum(
                    x["result"] == "FAIL" and "expected" in x and x["kind"] != "button"
                    for x in checks.values()
                ),
                "UI-017": sum(
                    x["result"] == "FAIL" and x.get("kind") == "button" for x in checks.values()
                ),
                "CONSOLE": c.get("console_error", 0),
            }
            for rule, value in measures.items():
                if value:
                    findings.append({"key": key, "rule": rule, "value": value})
    return {
        **({"state_map": state_map(runs)} if any(r.get("explore") for r in runs) else {}),
        "ruleset": RULESET,
        "findings": findings,
        "coverage": totals,
        "gaps": gaps,
        "cases": cases,
        "status": "INCOMPLETE" if gaps else "REVIEW" if findings else "OBSERVED",
    }
