"""W4.UI.8 visual checks. Only render synthetic pages unless --live is explicit."""

import argparse
import base64
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright
from testos_cli.ui_report import fingerprint
from testos_cli.ui_vision import VISUAL, vision
from testos_gui.tour import VISUAL_HINTS

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "work" / "w4-visual-46"
CASES = {
    "A": ("studio", False),
    "B": ("trails", True),
    "C": ("studio", True),
    "D": ("trails", False),
}
KEY = "chromium-desktop-light-p0"
Row = dict[str, Any]


def markup(scene: str, fault: bool) -> str:
    base = """<!doctype html><meta charset=utf-8><style>
    *{box-sizing:border-box}body{margin:0;font:20px Arial;color:#14223b;background:#eaf1f6}
    main{margin:40px;background:white;border-radius:18px;height:420px;padding:36px}
    header{font:bold 14px Arial;letter-spacing:3px;color:#286452}
    h1{margin:24px 0;font-size:38px}p{color:#496079}
    section{position:absolute;left:76px;top:215px;width:688px;height:76px;
    background:#edf3ff;border-radius:10px;padding:20px;font:bold 26px Arial}
    button{font:bold 21px Arial;position:absolute;height:52px;border:0;
    border-radius:8px;width:154px;right:12px;top:12px;background:#254bc0;color:white}
    footer{margin-top:178px;color:#496079;font:18px Arial}
    </style>"""
    if scene == "studio":
        return (
            base
            + """
        <main><header>STUDIO &nbsp; / &nbsp; LIBRARY</header>
        <h1>Design collection</h1><p>Organize your illustration boards.</p>
        <section>New board <button id=first style="background:#d1dcfc;color:#173274;
        right:OFFSETpx">Preview</button><button id=second>Publish</button></section>
        <footer>Shared with the design team</footer></main>""".replace(
                "OFFSET", "67" if fault else "184"
            )
        )
    return (
        base
        + """
    <style>body{background:#deefe9}section{background:#eff8f4;color:#145244}
    span{display:block;overflow:hidden;white-space:nowrap;width:WIDTHpx}
    </style><main><header>EXPLORER &nbsp; / &nbsp; ROUTES</header>
    <h1>Weekend hikes</h1><p>Choose your next trail.</p>
    <section><span>Mountain adventure</span><button style="background:#226151">View trail</button>
    </section><footer>Distance 8 km &nbsp; · &nbsp; Moderate difficulty</footer></main>""".replace(
            "WIDTH", "126" if fault else "396"
        )
    )


def render(audit: bool = False) -> dict[str, bytes]:
    pages = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name, (scene, fault) in CASES.items():
            page = browser.new_page(viewport=dict(width=840, height=500), offline=True)
            page.set_content(markup(scene, fault))
            if scene == "studio":
                observed = page.evaluate(
                    "first.getBoundingClientRect().right>second.getBoundingClientRect().left"
                )
            else:
                observed = page.locator("span").evaluate("e=>e.scrollWidth>e.clientWidth")
            if observed is not fault:
                raise RuntimeError("Synthetic geometry mismatch")
            pages[name] = page.screenshot()
            if audit:
                expected = {"B": ["clipping", "W"], "C": ["overlap", "E"]}.get(name)
                hints = page.evaluate(VISUAL_HINTS)
                if hints != ([expected] if expected else []):
                    raise RuntimeError(f"Unexpected browser hints for {name}: {hints}")
                record, reply = [
                    json.loads(line)
                    for line in (OUT / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
                ]
                if not (
                    record["id"] == name
                    and record["digest"] == reply["digest"]
                    and fingerprint(pages[name]) == record["sha"] == reply["reference"]
                    and pages[name] == (OUT / f"{name}.png").read_bytes()
                ):
                    raise RuntimeError("Review does not match rendered evidence")
                review = reply["review"]
                model = [[f["kind"], f["region"]] for f in review["findings"]]
                print(
                    json.dumps(
                        dict(
                            id=name,
                            expected=expected,
                            browser=hints,
                            model=model,
                            status=review["status"],
                            matched=model == hints and review["status"] != "uncertain",
                        )
                    )
                )
            page.close()
        browser.close()
    return pages


def handoff(pages: dict[str, bytes]) -> None:
    html = """<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:;
    style-src 'unsafe-inline'; script-src 'unsafe-inline'">
    <title>TestOS · 独立复核</title><style>
    body{font:16px/1.65 system-ui;margin:32px auto;max-width:840px;color:#19304a;padding:0 16px}
    img,textarea{width:100%}textarea,select,button{padding:10px;border-radius:6px;font:inherit}
    textarea{box-sizing:border-box;display:block;margin:12px 0}section{margin-bottom:48px}
    button{background:#123754;color:white;border:0;cursor:pointer}
    </style><h1>TestOS · 独立视觉复核</h1><p>请未参与开发的复核人独立查看每张图。
    只记录看得见的现象、位置和建议核对方法。无法判断时请说明原因。
    不填姓名、账号或其他个人资料。页面不联网，刷新后填写内容会清空。</p><form>"""
    for name, png in pages.items():
        img = base64.b64encode(png).decode("ascii")
        html += f"""<section data-sha="{fingerprint(png)}"><h2>截图 {name}</h2>
        <img alt="{name}" src="data:image/png;base64,{img}"><label>观察结果
        <select required><option value="">请选择</option><option>发现问题</option>
        <option>没有明显问题</option><option>无法判断</option></select></label>
        <textarea required aria-label="复核说明 {name}" placeholder="请写下判断依据"></textarea>
        </section>"""
    html += """<button>保存复核记录</button></form><script>
    document.querySelector("form").onsubmit=e=>{
      e.preventDefault();
      const rows=[...document.querySelectorAll("section")].map(s=>({
        id:s.querySelector("img").alt,sha:s.dataset.sha,status:s.querySelector("select").value,
        notes:s.querySelector("textarea").value.trim()}));
      if(rows.some(r=>!r.notes))return;
      const a=document.createElement("a");
      a.href=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:"application/json"}));
      a.download="visual-review.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
    }</script>"""
    (OUT / "review.html").write_text(html, encoding="utf-8")


def run_live(pages: dict[str, bytes], names: list[str]) -> None:
    sys.path.insert(0, str(ROOT / "apps" / "desktop"))
    import local_models

    folder = Path(os.environ["LOCALAPPDATA"]) / "TestOS"
    active = local_models.profiles({"op": "models"}, folder)["active"]
    model = local_models.profiles({"op": "assistant", "id": active}, folder)
    if model["model"] != "step-5":
        raise ValueError("Unexpected default model")
    for name in names:
        png = pages[name]
        if png != (OUT / f"{name}.png").read_bytes():
            raise ValueError("Preview changed")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ref = dict(ticket="0" * 32, key=KEY, sha=fingerprint(png), format=VISUAL)
            dest = root / ref["ticket"]
            dest.mkdir()
            (dest / (KEY + ".png")).write_bytes(png)
            digest = vision(root, dict(ref, action="provider"), model)["digest"]
            with (OUT / f"{name}.jsonl").open("x", encoding="utf-8") as log:
                print(
                    json.dumps(dict(id=name, sha=ref["sha"], digest=digest)), file=log, flush=True
                )
                try:
                    reply = vision(root, dict(ref, action="vision", approved=digest), model)
                    if reply["reference"] != ref["sha"] or reply["digest"] != digest:
                        raise ValueError("Mismatched response")
                except Exception as exc:
                    code = re.match(r"HTTP \d{3}", str(exc))
                    reason = code[0] if code else type(exc).__name__
                    if "视觉复核结果格式无效" in str(exc):
                        reason = "invalid_format"
                    print(json.dumps(dict(error=reason)), file=log)
                    print(name, reason)
                    raise SystemExit(1) from None
                print(json.dumps(reply, ensure_ascii=False), file=log)
                print(name, reply["review"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", nargs="+", choices=list(CASES))
    mode.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    images = render(args.audit)
    if args.audit:
        raise SystemExit(0)
    if args.live:
        run_live(images, args.live)
    else:
        for key, data in images.items():
            file = OUT / f"{key}.png"
            if file.exists() and data != file.read_bytes():
                raise ValueError("Existing evidence differs")
            file.write_bytes(data)
        handoff(images)
        print("Offline only", OUT)
