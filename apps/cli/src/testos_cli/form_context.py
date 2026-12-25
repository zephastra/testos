"""Explicit local capture and separately reviewed sharing for form exploration."""

import asyncio
import hashlib
import json
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from testos_gui.captions import public_caption
from testos_gui.tour import Tour, run_tour

from .local_fixture import regular
from .local_retest import read, write
from .project_scan import fingerprint
from .ui_tour import pin_map

Row = dict[str, Any]


def capture_context(folder: Path, plan: Tour, draft: Row, image: bool, approval: str = "") -> Row:
    if (
        draft["goal"] != "forms"
        or not draft["actions"]
        or plan.session
        or plan.toggles
        or (image and len(plan.pages) != 1)
    ):
        raise ValueError("Require an isolated discovery. Images need a single page")
    token = approval.partition(".")[0] if approval else uuid4().hex
    grant = dict(
        protocol="form.context/1",
        origin=plan.origin,
        pages=plan.pages,
        source=draft["sha"],
        plan=fingerprint(draft),
        image=image,
        effect="Local GET only. Save short captions and optional masked viewport locally. "
        "Review for private information before sharing. No model, no interaction.",
    )
    stamp = token + "." + fingerprint([token, grant])
    if not approval:
        return dict(grant, approval=stamp)
    if not re.fullmatch("[a-f0-9]{32}", token) or stamp != approval:
        raise ValueError("Review the exact context capture")
    root = folder.absolute().parent / ("context-" + token)
    root.mkdir()
    write(root / "approval.json", dict(grant=grant, approval=stamp))
    capture, executable = pin_map(Tour.model_validate(dict(plan.model_dump(), pixels=image)))
    hints: dict[str, dict[int, dict[str, str]]] = {}
    runs, images = asyncio.run(run_tour(capture, chromium_path=executable, form_captions=hints))
    if len(runs) != 1 or runs[0].get("unavailable") or runs[0]["unreached"]:
        raise ValueError("Incomplete discovery")
    nodes = {n["page"]: n for n in runs[0]["nodes"]}
    cards = {}
    for a in draft["actions"]:
        node = nodes[a["page"]]
        state = node["state"]
        if (
            node["gaps"]
            or node["navigation"] != "loaded"
            or state["surface"]["state"] != a["guard"]
            or not any(
                a["op"]["digest"] == c.get("digest")
                and a["kind"] == c.get("kind")
                and a["ordinal"] == c.get("ordinal")
                for c in [
                    *(json.loads(v) for v in state.get("candidates", [])),
                    *(dict(v, ordinal=i) for i, v in enumerate(state.get("affordances", []))),
                ]
            )
        ):
            raise ValueError("Discovery changed")
        cards[a["id"]] = hints.get(plan.pages[a["page"]], {}).get(a["ordinal"], {})
    digest = None
    if image:
        png = images[nodes[0]["key"]]
        if not 0 < len(png) <= 2_000_000:
            raise ValueError("Review a smaller viewport")
        digest = hashlib.sha256(png).hexdigest()
        with (root / "viewport.png").open("xb") as stream:
            stream.write(png)
    record = dict(approval=stamp, captions=cards, image_sha=digest)
    write(root / "context.json", record)
    return dict(
        context=root.name + ":" + fingerprint(record),
        local=root.name,
        captions=cards,
        image_sha=digest,
        execution="NOT_RUN",
        model_calls=0,
    )


def checked_context(folder: Path, draft: Row, ref: str, image: bool) -> tuple[Row, bytes]:
    if ref == "anonymous" and not image:
        return {}, b""
    rid, _, sha = ref.partition(":")
    if not re.fullmatch("context-[a-f0-9]{32}", rid):
        raise ValueError("Invalid context reference")
    root = folder.absolute().parent / rid
    if root.is_symlink() or root.is_junction():
        raise ValueError("Invalid context directory")
    record = read(root / "context.json")
    receipt = read(root / "approval.json")
    grant = receipt["grant"]
    token = rid.removeprefix("context-")
    cards = record["captions"]
    if (
        fingerprint(record) != sha
        or receipt["approval"] != record["approval"]
        or record["approval"] != token + "." + fingerprint([token, grant])
        or grant["plan"] != fingerprint(draft)
        or grant["source"] != draft["sha"]
        or grant["image"] != bool(record["image_sha"])
        or set(cards) != {a["id"] for a in draft["actions"]}
        or any(
            not isinstance(card, dict)
            or set(card) - {"heading", "section", "label"}
            or not all(public_caption(v) for v in card.values())
            for card in cards.values()
        )
    ):
        raise ValueError("Unreviewed context or source drift")
    png = b""
    if image:
        path = root / "viewport.png"
        regular(path)
        if len(draft["paths"]) != 1 or not grant["image"] or path.stat().st_size > 2_000_000:
            raise ValueError("Invalid image scope")
        png = path.read_bytes()
        if hashlib.sha256(png).hexdigest() != record["image_sha"] or not png.startswith(
            b"\x89PNG\r\n\x1a\n"
        ):
            raise ValueError("Image changed")
    return cards, png
