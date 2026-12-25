"""Shared local runner for the desktop bridge and the paired web client."""

import asyncio
import base64
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from testos_gui.inspection import local_origin
from testos_gui.tour import Tour, fixtures, run_tour
from testos_kernel.ui_review import RULES, RULESET, review

from .ui_report import fingerprint, render
from .ui_tour import pin_map, signature

Row = dict[str, Any]
IMAGE_KEY = re.compile(r"(chromium|firefox|webkit)-(desktop|mobile)-(light|dark)-p[0-9]{1,3}")


def save(folder: Path, name: str, value: Row) -> None:
    temp = folder / (uuid4().hex + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(folder / name)


def identity(plan: Tour, sample: bool) -> str:
    if plan.explore:
        return signature(plan, sample)
    value = {
        "rules": RULESET,
        "scope": "sample" if sample else "loopback",
        "plan": plan.model_dump(),
    }
    return fingerprint(json.dumps(value, sort_keys=True).encode())


def prepare(req: Row) -> tuple[Tour, bool]:
    if "session" in req:
        raise ValueError("Isolated test sessions require local CLI approval")
    sample = req.get("sample") is True
    url = "http://127.0.0.1/" if sample else str(req.get("url", "")).strip()
    origin = local_origin(url)
    path = urlsplit(url).path or "/"
    explore = req.get("explore")
    if explore is not None and (sample or explore != "state-v1"):
        raise ValueError("Invalid exploration mode")
    if sample:
        raw = {
            "pages": ["/", "/orders"],
            "assets": [],
            "toggles": [{"path": "/orders", "test_id": "filters"}],
        }
    else:
        raw = {
            "pages": [path, *req.get("pages", [])],
            "assets": req.get("assets", []),
            "toggles": [] if req.get("action") == "discover" else req.get("toggles", []),
            "discover": True,
        }
    plan = Tour.model_validate(
        {
            **raw,
            "origin": origin,
            "views": ["desktop", "mobile"] if req.get("mobile") else ["desktop"],
            "themes": ["light", "dark"] if req.get("dark") else ["light"],
            "pixels": req.get("pixels") is True,
            "max_pages": 128 if explore else 8,
            "depth":10 if explore else 2,
            "explore":explore,
        }
    )
    return plan, sample


def execute_local(root: Path, req: Row, previous: Row | None = None) -> Row:
    action = req["action"]
    if action not in ("discover", "run", "preview"):
        raise ValueError("Unsupported operation")
    plan, sample = prepare(req)
    plan, executable = pin_map(plan)
    sha = identity(plan, sample)
    labels = req.get("labelHints") is True
    if labels and (
        action not in ("preview", "discover") or sample or plan.toggles or plan.pixels
        or len(plan.views) != 1 or len(plan.themes) != 1
    ):
        raise ValueError("短标签仅限单视图的只读发现")
    approval = fingerprint(("label-hints-v1:" + sha).encode()) if labels else sha
    if previous and previous["plan_hash"] != sha:
        raise ValueError("复测必须使用相同计划")
    if action == "preview":
        return {"ticket": uuid4().hex, "digest": approval, "plan": plan.model_dump()}
    if req.get("approved") != approval:
        raise ValueError("测试计划已改变，请重新确认")
    ticket = str(req.get("ticket", ""))
    if not re.fullmatch("[a-f0-9]{32}", ticket):
        raise ValueError("Invalid ticket")
    folder = root / ticket
    folder.mkdir(parents=True)
    save(folder, "plan.json", plan.model_dump())

    def progress(data: Row) -> None:
        save(folder, "progress.json", data)

    # Ephemeral side channel for the requesting editor only. Never merge into the report.
    hints: dict[str, str] = {}
    runs, images = asyncio.run(
        run_tour(plan, progress=progress, label_hints=hints if labels else None,
                 chromium_path=executable)
        if executable else run_tour(plan, progress=progress, label_hints=hints)
        if labels else run_tour(plan, fixtures(True) if sample else None, progress=progress)
    )
    progress({"stage": "report"})
    for group in runs:
        for node in group["nodes"]:
            key = node["key"]
            if key in images:
                node["sha256"] = fingerprint(images[key])
                (folder / (key + ".png")).write_bytes(images[key])
            elif plan.pixels:
                node["gaps"].append("no_image")
    data = {
        **review(runs, len(plan.pages)),
        "runs": runs,
        "sample": sample,
        "plan_hash": sha,
        "run_id": ticket,
    }
    if previous:
        data["original"] = previous["run_id"]

        def shape(row: Row) -> list[Any]:
            return [
                (
                    r["profile"],
                    r.get("engine_version"),
                    r.get("os"),
                    [(n["key"], n["state"].get("items")) for n in r["nodes"]],
                )
                for r in row["runs"]
            ]

        if shape(previous) != shape(data) or data["gaps"]:
            data["status"] = "INCOMPLETE"
            data["gaps"].append({"key": "replay", "reason": "incomparable"})
        data["retest"] = (
            "NOT_REPRODUCED_IN_SCOPE" if data["status"] == "OBSERVED" else data["status"]
        )
    save(folder, "tour.json", data)
    (folder / "report.html").write_text(render(data), encoding="utf8")
    report_hash = fingerprint((folder / "tour.json").read_bytes())
    save(
        folder,
        "agent.json",
        {
            "run_id": ticket,
            "plan_hash": sha,
            "report_sha256": report_hash,
            "observations": data["findings"],
            **({"map":data["state_map"]["counts"]} if "state_map" in data else {}),
            "checks": [
                {
                    "key": n["key"],
                    "action": c["id"],
                    "result": c["result"],
                    "kind": c["kind"],
                    "expected": c.get("expected"),
                    "actual": c.get("actual"),
                    "fresh_state": n["state"].get("fresh_state"),
                    "opened": c.get("opened"),
                    "closed": c.get("closed"),
                }
                for r in runs
                for n in r["nodes"]
                for c in n["state"].get("checks", [])
            ],
            "expected": "Respect approved checks and restore state. Repair only the target app.",
            "signal": "After updating the running app write report_sha256 to retest.request.",
            "status": data["status"],
        },
    )
    save(
        folder,
        "manifest.json",
        {p.name: fingerprint(p.read_bytes()) for p in folder.iterdir() if p.is_file()},
    )
    return {
        **({"labelHints": hints} if labels else {}),
        "plan": plan.model_dump(),
        "routes": plan.pages,
        "rules": RULES,
        "report": data,
        "folder": str(folder),
        "sha": report_hash,
    }


def image_for(root: Path, req: Row) -> str:
    ticket = str(req["ticket"])
    key = str(req["key"])
    if not re.fullmatch("[a-f0-9]{32}", ticket) or not IMAGE_KEY.fullmatch(key):
        raise ValueError("Invalid reference")
    folder = root / ticket
    path = folder / (key + ".png")
    if (folder.is_symlink() or folder.is_junction() or path.is_symlink()
            or not path.is_file() or path.stat().st_size > 4000000):
        raise ValueError("截图过大或校验失败")
    data = path.read_bytes()
    if len(data) > 4000000 or fingerprint(data) != req.get("sha"):
        raise ValueError("截图过大或校验失败")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def archived(
    root: Path, ticket: str, sha: str | None = None, *, for_retest: bool = False
) -> Row:
    if not re.fullmatch("[a-f0-9]{32}", ticket):
        raise ValueError("Invalid ticket")
    folder = root / ticket
    if folder.is_symlink() or folder.is_junction():
        raise ValueError("Invalid folder")

    def read(name: str) -> bytes:
        path = folder / name
        if path.is_symlink() or path.stat().st_size > 32_000_000:
            raise ValueError("Invalid evidence")
        return path.read_bytes()

    manifest = json.loads(read("manifest.json"))
    plan_bytes = read("plan.json")
    payload = read("tour.json")
    digest = fingerprint(payload)
    if (
        not isinstance(manifest, dict)
        or manifest.get("plan.json") != fingerprint(plan_bytes)
        or manifest.get("tour.json") != digest
        or (sha is not None and sha != digest)
    ):
        raise ValueError("Evidence mismatch")
    plan = Tour.model_validate_json(plan_bytes)
    data = json.loads(payload)
    if (
        not isinstance(data, dict)
        or data.get("run_id") != ticket
        or data.get("plan_hash") != identity(plan, data["sample"])
    ):
        raise ValueError("Run or plan mismatch")
    if for_retest:
        for name in ("agent.json", "report.html"):
            if manifest.get(name) != fingerprint(read(name)):
                raise ValueError("Evidence mismatch")
        for group in data["runs"]:
            for node in group["nodes"]:
                if not plan.pixels and "sha256" not in node:
                    continue
                key = node["key"]
                if not IMAGE_KEY.fullmatch(key):
                    raise ValueError("Invalid screenshot key")
                name = key + ".png"
                expected = node.get("sha256")
                if (
                    not expected
                    or manifest.get(name) != expected
                    or fingerprint(read(name)) != expected
                ):
                    raise ValueError("Screenshot mismatch")
    return {
        "plan": plan.model_dump(),
        "routes": plan.pages,
        "rules": RULES,
        "report": data,
        "folder": str(folder),
        "sha": digest,
    }


def history(root: Path, req: Row, allowed: dict[str, str] | None = None) -> Row:
    candidates = []
    if root.is_dir():
        for folder in root.iterdir():
            if allowed is not None and folder.name not in allowed:
                continue
            if not re.fullmatch("[a-f0-9]{32}", folder.name):
                continue
            try:
                if folder.is_symlink() or folder.is_junction():
                    continue
                stamp = (folder / "tour.json").stat().st_mtime
            except OSError:
                continue
            candidates.append((stamp, folder.name))
    offset = max(0, int(req.get("offset", 0)))
    rows = []
    for stamp, ticket in sorted(candidates, reverse=True)[offset : offset + 20]:
        row: Row = {"ticket": ticket, "time": datetime.fromtimestamp(stamp, UTC).isoformat()}
        try:
            item = archived(root, ticket, allowed[ticket] if allowed is not None else None)
            report = item["report"]
            row.update(
                sha=item["sha"],
                sample=report["sample"],
                status=report["status"],
                target=item["plan"]["origin"] + item["routes"][0],
            )
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            row["status"] = "UNVERIFIED"
        rows.append(row)
    return {"items": rows, "more": offset + 20 < len(candidates)}


def dispatch(root: Path, req: Row) -> Row:
    if req["action"] == "history":
        return history(root, req)
    if req["action"] == "archive":
        return archived(root, str(req["ticket"]), str(req["sha"]))
    if req["action"] == "retest":
        ticket = str(req["ticket"])
        if not re.fullmatch("[a-f0-9]{32}", ticket):
            raise ValueError("Invalid ticket")
        folder = root / ticket
        signal = folder / "retest.request"
        if (
            not signal.is_file()
            or signal.is_symlink()
            or signal.stat().st_size > 128
            or signal.read_bytes().strip() != str(req["sha"]).encode()
        ):
            return {"waiting": True}
        try:
            source = archived(root, ticket, str(req["sha"]), for_retest=True)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError("原始证据缺失或校验失败，无法复测") from exc
        old = source["report"]
        plan = Tour.model_validate(source["plan"])
        if old["status"] != "REVIEW" or old["sample"] or old.get("original"):
            raise ValueError("无法重放已修改或不可比的记录")
        args = {
            "ticket": uuid4().hex,
            "approved": old["plan_hash"],
            "action": "run",
            "url": plan.origin + plan.pages[0],
            "pages": plan.pages[1:],
            "assets": plan.assets,
            "toggles": [t.model_dump() for t in plan.toggles],
            "mobile": "mobile" in plan.views,
            "dark": "dark" in plan.themes,
            "pixels": plan.pixels,
            "explore": plan.explore,
        }
        (folder / "retest.consumed").touch(exist_ok=False)
        return execute_local(root, args, old)
    if req["action"] == "progress":
        ticket = str(req["ticket"])
        if not re.fullmatch("[a-f0-9]{32}", ticket):
            raise ValueError("Invalid ticket")
        path = root / ticket / "progress.json"
        if not path.exists():
            return {}
        row: Row = json.loads(path.read_text(encoding="utf8"))
        return row
    if req["action"] == "image":
        image = image_for(root, req)
        if req.get("hints") is not True:
            return {"image": image}
        report = archived(root, req["ticket"])["report"]
        node = next(
            (n for r in report["runs"] for n in r["nodes"]
             if n["key"] == req["key"] and n.get("sha256") == req["sha"]), None
        )
        if node is None:
            raise ValueError("截图与巡检记录不匹配")
        return {"image": image, "hints": node["state"].get("visual_hints_v1")}
    return execute_local(root, req)
