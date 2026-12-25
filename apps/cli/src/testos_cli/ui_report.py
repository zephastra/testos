"""Read-only local evidence and visual comparison. Never load paths from a report."""

import hashlib
import io
import json
import re
from html import escape
from pathlib import Path
from typing import Any

from testos_contracts.ui_state import AccessibilityObservation
from testos_kernel.ui_review import RULES

Record = dict[str, Any]


def accessibility_summary(data: Record) -> Record:
    """Rebuild anonymous clues from the original observations, including partial views."""
    issues: list[Record] = []
    checked = incomplete = omitted = 0
    failures = {"axe_unavailable": 0, "axe_failed": 0, "axe_incomplete": 0}
    for run in data["runs"]:
        for node in run["nodes"]:
            for reason in failures:
                failures[reason] += int(reason in node["gaps"])
            raw = node["state"].get("axe")
            if raw is None:
                if not node["gaps"]:
                    raise ValueError("Missing accessibility evidence")
                continue
            result = AccessibilityObservation.model_validate(raw)
            if result.incomplete and "axe_incomplete" not in node["gaps"]:
                raise ValueError("Missing accessibility gap")
            checked += 1
            incomplete += int(bool(result.incomplete))
            if not result.violations:
                continue
            if len(issues) >= 32:
                omitted += 1
                continue
            issues.append(
                {
                    "view": node["key"],
                    "partial": bool(node["gaps"]) or node["navigation"] != "loaded",
                    "violations": dict(result.violations),
                    "targets": [t.model_dump() for t in result.targets],
                }
            )
    return dict(
        checked_views=checked,
        missing_views=data["coverage"]["registered"] - checked,
        incomplete_views=incomplete,
        gaps={reason: n for reason, n in failures.items() if n},
        issues=issues,
        omitted_issue_views=omitted,
    )


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_previous(folder: Path, sha: str, plan_hash: str) -> Record:
    payload = (folder / "tour.json").read_bytes()
    if fingerprint(payload) != sha:
        raise ValueError("上次报告摘要不匹配")
    data: Record = json.loads(payload)
    if data["plan_hash"] != plan_hash:
        raise ValueError("计划、数据或运行范围已改变")
    return data


def screenshot(folder: Path, key: str, sha: str) -> bytes:
    if not re.fullmatch("[a-z0-9-]{1,120}", key):
        raise ValueError("Invalid screenshot key")
    path = folder / f"{key}.png"
    if path.is_symlink() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("Invalid screenshot file")
    data = path.read_bytes()
    if fingerprint(data) != sha:
        raise ValueError("Screenshot digest mismatch")
    return data


def validate_replay(folder: Path, sha: str, plan_hash: str) -> Record:
    data = validate_previous(folder, sha, plan_hash)
    for run in data["runs"]:
        for node in run["nodes"]:
            if "sha256" in node:
                screenshot(folder, node["key"], node["sha256"])
    return data


def compare(runs: list[Record], old: Record, folder: Path, images: dict[str, bytes]) -> None:
    from PIL import Image, ImageChops

    for run in runs:
        previous = next((r for r in old["runs"] if r["profile"] == run["profile"]), None)
        for n in run["nodes"]:
            key = n["key"]
            prev = next((x for x in (previous or {}).get("nodes", []) if x["key"] == key), None)
            if (
                not previous
                or not prev
                or n["gaps"]
                or prev["gaps"]
                or key not in images
                or any(previous.get(k) != run.get(k) for k in ("os", "engine_version", "viewport"))
                or prev["state"].get("items") != n["state"].get("items")
            ):
                n["gaps"].append("incomparable")
                continue
            try:
                before = screenshot(folder, key, prev["sha256"])
                a = Image.open(io.BytesIO(before)).convert("RGB")
                b = Image.open(io.BytesIO(images[key])).convert("RGB")
                if a.size != b.size or list(a.size) != run["viewport"]:
                    raise ValueError
                diff = ImageChops.difference(a, b)
                r, g, blue = diff.split()
                mask = ImageChops.lighter(ImageChops.lighter(r, g), blue).point(
                    lambda x: 255 if x else 0
                )
                pixels = mask.histogram()[255]
                n["visual"] = {"pixels": pixels, "bounds": mask.getbbox()}
                regions = n["state"].get("dynamic_text")
                if regions and regions == prev["state"].get("dynamic_text"):
                    # Keep the full baseline gate. Attribute differences without hiding any.
                    n["visual"]["regions"] = [
                        mask.crop(tuple(region["box"])).histogram()[255] for region in regions
                    ]
                if pixels:
                    marked = Image.composite(Image.new("RGB", a.size, "#ff4272"), b, mask)
                    buf = io.BytesIO()
                    marked.save(buf, format="PNG")
                    images[key + "-diff"] = buf.getvalue()
                    images[key + "-before"] = before
            except (OSError, ValueError, KeyError):
                n["gaps"].append("baseline_missing_or_changed")


def gap_text(gap: Record) -> str:
    labels = {
        "state_mismatch": "状态记录缺失或操作后未恢复",
        "session_not_confirmed": "登录未确认，未进入应用",
        "session_access_lost": "会话失效或拒绝访问，巡检已停止",
        "session_role_mismatch": "响应未确认当前角色，巡检已停止",
        "session_document_unconfirmed": "响应不是已确认的应用页面",
        "session_transport_failure": "会话请求中断",
        "session_resource_incomplete": "角色页面资源受限，已停止后续操作",
        "missing_surface": "未取得初始界面状态",
        "blocked_origin": "跨来源请求已拦截",
        "blocked_path": "资源路径未获批准",
        "blocked_method": "非 GET 请求已拦截",
        "blocked_navigation": "额外导航已拦截",
        "blocked_interaction": "试操作请求已拦截",
        "amount_already_visible": "操作前已显示预期金额，无法判断变化",
        "command_precondition": "目标字段已存在或命令选项不可用，未执行操作",
        "command_unstable": "命令结果未稳定，无法核对新增字段",
        "control_changed": "控件已变化，需重新确认",
        "result_unavailable": "观察目标缺失、已变化或数值格式不明确",
        "dynamic_text_unmatched": "动态文字缺失、格式不符或位置不唯一，请重新核对计划",
        "dynamic_text_unstable": "动态文字之外的内容或位置不稳定，未确认恢复",
        "restore_failed": "未能核对新会话的初始状态，请检查页面变化与控件",
        "precondition": "操作前置条件不满足",
    }
    types = {
        "script": "脚本",
        "stylesheet": "样式表",
        "image": "图片",
        "font": "字体",
        "fetch": "Fetch",
        "xhr": "XHR",
        "document": "文档",
        "other": "其他",
    }
    reason = gap["reason"]
    details = "、".join(
        f"{types.get(kind, '其他')} × {count}" for kind, count in gap.get("resources", {}).items()
    )
    return " · ".join(filter(None, [labels.get(reason, ""), details, reason]))


def render(data: Record) -> str:
    cov = data["coverage"]

    overview = ""
    if "state_map" in data:
        graph = data["state_map"]
        counts = graph["counts"]
        items = []
        for profile in graph["profiles"]:
            for page in profile["pages"]:
                link = escape(profile["profile"]) + "-p" + str(page["page"])
                items.append(
                    f'<tr><td><a href="#{link}">{escape(profile["profile"])}'
                    f" · P{page['page']}</a></td>"
                    f"<td>{page['states']}</td><td>{len(page['transitions'])}</td>"
                    f"<td>{page['verified']}</td><td>{page['failed']}</td>"
                    f"<td>{page['unverified']}</td><td>{page['gaps']}</td></tr>"
                )
        stats = [
            n["state"]["inventory"]
            for r in data["runs"]
            for n in r["nodes"]
            if "inventory" in n["state"]
        ]
        blocked = {
            n["key"]
            for r in data["runs"]
            for n in r["nodes"]
            if "blocked_path" in n["gaps"] or "blocked_origin" in n["gaps"]
        }
        detail = ""
        for run in data["runs"]:
            session = run.get("session")
            if session:
                state = "中止" if session["failure"] else "已确认"
                outside = sum(n["state"].get("outside_role_count", 0) for n in run["nodes"])
                if "routes" in session:
                    reached = sum(n["navigation"] == "loaded" for n in run["nodes"])
                    detail += f"<p>角色范围已加载 {reached} / {int(session['routes'])} 页</p>"
                detail += (
                    f"<p>测试角色 {escape(session['role'])} · 会话{state} · "
                    f"核对文档 {session['documents']} 次（含复查） · "
                    f"未纳入本角色范围的链接 {outside} 个（按页面去重）</p>"
                )
        if stats:
            detail += (
                f"<p>已记录 {len(stats)} 个页面视图的控件。"
                f"按钮 {sum(int(s['buttons']) for s in stats)}"
                f" · 表单 {sum(int(s['forms']) for s in stats)}"
                f" · 画布 {sum(int(s['canvases']) for s in stats)}。"
                "包含隐藏元素，发现不代表已验证。</p>"
            )
        if blocked and not any(r.get("session") for r in data["runs"]):
            detail += (
                f"<p>{len(blocked)} 个视图的资源受限，"
                "相关告警须在补齐依赖后复核。"
                "可用 ui-map --mode assets 生成同源静态资源草案，"
                "逐项确认后再巡检。</p>"
            )
        overview = (
            f"<h2>界面状态地图 · {counts['states']} 个状态 · {counts['transitions']} 次交互</h2>"
            f"<p>发现 {counts['outside']} 处计划外链接。仅统计登记范围，按页面和环境分别计数。</p>"
            f"{detail}"
            "<details open><summary>按页面查看</summary><table><thead><tr><th>页面</th>"
            "<th>状态</th><th>交互</th><th>已核对</th><th>失败</th><th>未核对</th><th>缺口</th>"
            "</tr></thead><tbody>" + "".join(items) + "</tbody></table></details>"
        )

    def panel(node: Record) -> str:
        key = node["key"]
        assert re.fullmatch("[a-z0-9-]+", key)
        issues = " · ".join(
            f"{RULES[i['rule']]} × {i['value']}" for i in data["findings"] if i["key"] == key
        )
        pics = ""
        if "sha256" in node:
            labels = [("", "当前")]
            if node.get("visual", {}).get("pixels"):
                labels = [("-before", "基线"), ("", "当前"), ("-diff", "变化像素")]
            pics = "".join(
                f'<a href="{key}{suffix}.png"><img loading="lazy" '
                f'src="{key}{suffix}.png">{label}</a>'
                for suffix, label in labels
            )
        state = node["state"]
        steps = ""
        if "axe" in state:
            observation = AccessibilityObservation.model_validate(state["axe"])
            descriptions = {
                "label": "表单字段缺少可识别的标签",
                "button-name": "按钮缺少可识别的名称",
                "image-alt": "图片缺少替代文本",
                "color-contrast": "文字与背景的对比度不足",
            }
            for rule, count in observation.violations:
                locations = [
                    f"{t.tag} 第 {t.ordinal + 1} 个" for t in observation.targets if t.rule == rule
                ]
                hint = " · 位置提示 " + "、".join(locations) if locations else ""
                steps += f"<li>{descriptions[rule]} × {count}{hint}</li>"
            if observation.targets:
                steps += "<li>位置按页面中同类元素的文档顺序计数，排除隐藏类型的输入框。</li>"
        if "axe_unavailable" in node["gaps"]:
            steps += "<li>无障碍检查未运行。请核对本地 axe-core 4.10.3 的文件路径与版本。</li>"
        if "axe_failed" in node["gaps"] or "axe_incomplete" in node["gaps"]:
            steps += "<li>无障碍检查未完成，需复核。</li>"
        mismatch = state.get("recovery_mismatch", [])
        if mismatch:
            labels_by_key = {
                "loaded": "重新加载受限",
                "snapshot": "页面文字或控件快照不一致",
                "surface": "控件结构或状态不一致",
            }
            mismatch_text = "、".join(v for k, v in labels_by_key.items() if k in mismatch)
            steps += f"<li>复查未通过 · {mismatch_text}。请对照未操作时的页面变化。</li>"
        if state.get("dynamic_text"):
            count = len(state["dynamic_text"])
            changes = state.get("dynamic_pixels")
            detail = (
                f"重复截图时区域内变化 {int(changes)} 像素"
                if changes is not None
                else "没有可核对的区域像素计数"
            )
            steps += f"<li>已批准 {count} 处动态文字，{detail}。基线对比仍包括这些区域。</li>"
            for index, pixels in enumerate(node.get("visual", {}).get("regions", []), 1):
                steps += f"<li>区域 {index} 与基线差异 {int(pixels)} 像素</li>"
        for check in state.get("checks", []):
            if check.get("reason") == "prior_step":
                steps += "<li>前一步未通过，已跳过 · UNTESTED</li>"
            if "expected" not in check:
                continue
            expected, actual = check["expected"], check["actual"]
            goal = {
                "change": "页面变化",
                "disabled": "最终禁用",
                "restore": "试填或切换后还原",
                "command": "添加字段并复位选项",
            }
            facts = [f"执行 {actual['completed']}/{expected['repeat']}", goal[expected["state"]]]
            if effect := expected.get("effect"):
                facts.append(
                    f"依据 {effect['source']} · 选取 {effect['option']}"
                    f" · 新增 {effect['target']} ({effect['kind']})"
                )
                if "matches" in actual:
                    facts.append(f"匹配字段 {actual['matches']} 个")
                    facts.append("字段可用" if actual["usable"] else "未找到唯一可用字段")
                    facts.append("选项已复位" if actual["reset"] else "选项未复位")
            if (
                check["kind"] == "select"
                and actual.get("changed") is False
                and check.get("before")
                and check.get("observed")
                and check["before"] != check["observed"]
            ):
                facts.append("选项未保持，但页面控件发生变化。请核实选择是否用于触发其他操作")
                if type(check.get("control_delta")) is int:
                    facts.append(f"选择后控件数量变化 {check['control_delta']:+d}")
            if check["kind"] in ("number", "length", "range", "tab", "radio", "date", "time"):
                facts.append(
                    {
                        "radio": "切换单选项并恢复原选择",
                        "date": "日期约束与还原",
                        "time": "时间约束与还原",
                        "number": "最小值、最大值与越界值",
                        "length": "最小长度",
                        "range": "滑块拖动",
                        "tab": "选项卡切换",
                    }[check["kind"]]
                )
                case_labels = {
                    "case_valid": "有效值",
                    "case_under": "低于最小值",
                    "case_min": "最小值",
                    "case_max": "最大值",
                    "case_over": "超过最大值",
                    "case_short": "低于最短长度",
                    "case_length": "最短长度",
                    "required_empty": "必填留空",
                }
                facts.extend(
                    f"{case_labels[k]} {'✓' if v else '×'}"
                    for k, v in actual.items()
                    if k in case_labels
                )
            if expected.get("cents"):
                facts.append(f"新出现金额 {expected['cents'] / 100:.2f}")
            if watch := expected.get("watch"):
                facts.append(
                    f"观察结果 #{watch['slot'] + 1} · {watch['relation']} "
                    + str(watch.get("value") or "")
                )
                facts.append(
                    {True: "满足预期", False: "未满足预期", None: "未判定"}[actual.get("matched")]
                )
            for field, label in (
                ("changed", "发生变化"),
                ("disabled", "已禁用"),
                ("amount_visible", "金额可见"),
                ("valid", "合法值已接受"),
                ("required_empty", "空值被拒绝"),
                ("restored", "已还原"),
            ):
                if field in actual:
                    facts.append(label + (" ✓" if actual[field] else " ×"))
            steps += (
                "<li>"
                + escape(
                    " · ".join(
                        [f"#{check['ordinal'] + 1} {check['kind']}", *facts, check["result"]]
                    )
                )
                + "</li>"
            )
        if "fresh_state" in state:
            steps += (
                "<li>"
                + ("新会话与初始页面一致" if state["fresh_state"] else "未能核对初始状态")
                + "</li>"
            )
        trace = ""
        if "state_map" in data:
            transitions = []
            for check in state.get("checks", []):
                if check.get("executed"):
                    markers = " → ".join(
                        escape(str(check.get(field) or "缺证")[:10])
                        for field in ("before", "observed", "after")
                    )
                    transitions.append(
                        f"<li>{escape(check['kind'])} · {escape(check['result'])}"
                        f" · <code>{markers}</code></li>"
                    )
            if transitions:
                trace = (
                    "<details><summary>操作前 → 观察时 → 操作后 · 状态摘要</summary>"
                    "<ol>" + "".join(transitions) + "</ol></details>"
                )
        empty = "采集不完整，需复核" if node["gaps"] else "未见规则告警"
        return (
            f"<article id='{key}'><b>{key}</b><p>{issues or empty}</p>{trace}"
            f"<ol>{steps}</ol><div>{pics}</div></article>"
        )

    rows = "".join(panel(n) for r in data["runs"] for n in r["nodes"])
    edges = "".join(
        f"<li>{r['profile']} · P{e['from']} → "
        + (f"P{e['to']}" if e["to"] >= 0 else "范围外")
        + f" · {e['reason']}</li>"
        for r in data["runs"]
        for e in r["edges"]
    )
    gaps = "".join(f"<li>{escape(g['key'])} · {escape(gap_text(g))}</li>" for g in data["gaps"])
    if any(g["reason"] == "blocked_origin" for g in data["gaps"]):
        gaps += (
            "<li>页面加载成功仍可能缺少依赖。请核对站点依赖和本机响应是否发生变化，"
            "再在授权范围内复测。仅凭拦截无法判定是应用缺陷。</li>"
        )
    methods = "".join(
        f"<li>{x['key']} · #{x['ordinal']} {escape(x['control'])} · "
        f"{x['method']} · {x['result']} · {x['reason']}</li>"
        for x in data["cases"]
    )
    note = escape(json.dumps(data.get("diagnosis", "未请求"), ensure_ascii=False, indent=2))
    return f"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';
 img-src 'self' file:"><title>TestOS · UI 回归</title>
<style>body{{background:#08111e;color:#c2d3e8;font:16px/1.75 system-ui;margin:5vh auto;
padding:0 18px;max-width:1050px}}h1,b,a{{color:#70efd1}}h2{{color:white}}small{{letter-spacing:3px}}
article,details{{background:#101f33;border:1px solid #29435f;border-radius:14px;margin:14px 0;
padding:18px}}div{{display:flex;gap:1em}}img{{display:block;width:100%;max-height:240px;
object-fit:contain}}a{{min-width:0}}p{{color:#ffd197}}pre{{white-space:pre-wrap}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:8px;
border-bottom:1px solid #29435f}}details{{overflow:auto}}
article:target{{border-color:#70efd1}}summary{{cursor:pointer}}li,pre{{overflow-wrap:anywhere}}</style>
<small>TESTOS / UI · {data["ruleset"]}</small><h1>{data["status"]} · 界面巡检</h1>
{len(data["runs"])} 组环境 · 复测 {data.get("retest", "—")} · 已加载
{cov["loaded"]}/{cov["registered"]} 个登记页面实例
<h2>发现 {cov["discovered"]} 个控件 · 操作 {cov["operated"]} · 验证 {cov["verified"]}
 · 失败 {cov["failed"]}</h2>
未验证 {cov["discovered"] - cov["verified"]} 个控件。
按环境分别计数。未验证控件不算通过，此报告不批准发布。
{overview}
<details><summary>页面地图与导航记录</summary><ul>{edges}</ul></details>
<details><summary>组件计划与未执行原因</summary><ul>{methods}</ul></details>
<details open><summary>采集缺口 · {len(data["gaps"])}</summary><ul>{gaps}</ul></details>
<details><summary>模型排查建议 · 需人工复核</summary><pre>{note}</pre></details>
{rows}</html>"""
