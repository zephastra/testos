"""Read-only local evidence and visual comparison. Never load paths from a report."""

import hashlib
import io
import json
import re
from html import escape
from pathlib import Path
from typing import Any

from testos_kernel.ui_review import RULES

Record = dict[str, Any]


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
                before = (folder / f"{key}.png").read_bytes()
                if fingerprint(before) != prev["sha256"]:
                    raise ValueError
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
        "blocked_origin": "跨来源请求已拦截",
        "blocked_path": "资源路径未获批准",
        "blocked_method": "非 GET 请求已拦截",
        "blocked_navigation": "额外导航已拦截",
    }
    types = {
        "script": "脚本", "stylesheet": "样式表", "image": "图片", "font": "字体",
        "fetch": "Fetch", "xhr": "XHR", "document": "文档", "other": "其他",
    }
    reason = gap["reason"]
    details = "、".join(
        f"{types.get(kind, '其他')} × {count}"
        for kind, count in gap.get("resources", {}).items()
    )
    return " · ".join(filter(None, [labels.get(reason, ""), details, reason]))


def render(data: Record) -> str:
    cov = data["coverage"]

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
        return f"<article><b>{key}</b><p>{issues or '未见规则告警'}</p><div>{pics}</div></article>"

    rows = "".join(panel(n) for r in data["runs"] for n in r["nodes"])
    edges = "".join(
        f"<li>{r['profile']} · P{e['from']} → "
        + (f"P{e['to']}" if e["to"] >= 0 else "范围外")
        + f" · {e['reason']}</li>"
        for r in data["runs"]
        for e in r["edges"]
    )
    gaps = "".join(
        f"<li>{escape(g['key'])} · {escape(gap_text(g))}</li>" for g in data["gaps"]
    )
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
summary{{cursor:pointer}}li,pre{{overflow-wrap:anywhere}}</style>
<small>TESTOS / UI · {data["ruleset"]}</small><h1>{data["status"]} · 界面巡检</h1>
{len(data["runs"])} 组环境 · 复测 {data.get("retest", "—")} · 已加载
{cov["loaded"]}/{cov["registered"]} 个登记页面实例
<h2>发现 {cov["discovered"]} 个控件 · 操作 {cov["operated"]} · 验证 {cov["verified"]}
 · 失败 {cov["failed"]}</h2>
未验证 {cov["discovered"] - cov["verified"]} 个控件。
按环境分别计数。未验证控件不算通过，此报告不批准发布。
<details><summary>页面地图与导航记录</summary><ul>{edges}</ul></details>
<details><summary>组件计划与未执行原因</summary><ul>{methods}</ul></details>
<details open><summary>采集缺口 · {len(data["gaps"])}</summary><ul>{gaps}</ul></details>
<details><summary>模型排查建议 · 需人工复核</summary><pre>{note}</pre></details>
{rows}</html>"""
