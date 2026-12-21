"""From a single signed-off entry, follow only observed links in the registered role."""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from testos_cli.ui_map import load_map, propose, summary
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour


def trial(home, folder, name, role, mode):
    folder.mkdir()
    instance = folder / "instance"
    previous = os.getenv("TESTOS_ROLE_REPLAY")
    originals = []
    port = 0
    if previous:
        prior = Path(previous).resolve() / folder.name
        originals = json.loads((prior / "index.json").read_bytes())
        old, _ = load_map(prior / originals[0]["id"], originals[0]["sha"])
        port = urlsplit(old.origin).port
    script = Path(__file__).with_name("role_host.py")
    args = [
        home / "env/Scripts/python.exe",
        "-I",
        "-B",
        script,
        name,
        role,
        instance,
        home / "before" / name / "index.json",
        mode,
        str(port),
    ]
    with subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as process:
        try:
            site = json.loads(process.stdout.readline())
            pages = site["pages"]
            plan, _ = pin_map(
                Tour(
                    origin=f"http://127.0.0.1:{site['port']}",
                    discover=True,
                    explore="state-v1",
                    data_revision="synthetic-v1",
                    pages=pages[:1],
                    session=dict(role=role, routes=pages),
                    assets=site["assets"],
                    max_pages=10,
                    depth=5,
                )
            )
            runs = []
            for _ in range(8):
                # Isolated operator control: each revision is checked against the reference.
                assert set(plan.pages) <= set(pages) and plan.assets == site["assets"]
                assert all(op.expect == "restore" for op in plan.toggles)
                out, _, sha = execute(plan, folder, "", allow_session=True)
                saved, data = load_map(out, sha)
                assert plan == saved
                access = json.loads((instance / "counts.json").read_bytes())
                assert access["unexpected"] == 0 and access["logins"] == len(runs) + 1
                row = dict(
                    id=out.name,
                    sha=sha,
                    pages=plan.pages,
                    session=data["runs"][0].get("session"),
                    contacts=access,
                    **summary(data),
                )
                if originals:
                    original = originals[len(runs)]
                    old, old_data = load_map(prior / original["id"], original["sha"])
                    assert old == plan and old_data["plan_hash"] == data["plan_hash"]
                    row["prior"] = original["id"]
                    row["same_coverage"] = old_data["coverage"] == data["coverage"]
                runs.append(row)
                (folder / "index.json").write_text(json.dumps(runs, indent=2))
                print(
                    folder.name,
                    len(runs),
                    row["status"],
                    row["coverage"],
                    sorted(set(g["reason"] for g in data["gaps"])),
                    flush=True,
                )
                if data["gaps"] or plan.toggles:
                    break
                if set(plan.pages) != set(pages):
                    plan, _ = propose(plan, data, "pages")
                elif mode == "expiry":
                    raise AssertionError("Session expiry not detected")
                else:
                    plan, _ = propose(plan, data, "checks")
            if originals:
                assert len(originals) == len(runs)
            if mode == "expiry":
                assert row["session"]["failure"] == "session_access_lost"
                assert row["coverage"]["loaded"] == 1 and access["refused"] == 1
                assert row["status"] == "INCOMPLETE" and not row["coverage"]["operated"]
            else:
                assert set(plan.pages) == set(pages) and row["coverage"]["loaded"] == len(pages)
                assert row["coverage"]["operated"] > 0 and not row["session"]["failure"]
        finally:
            if process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    source, root = (Path(v).resolve() for v in sys.argv[1:3])
    root.mkdir()
    for app in sys.argv[3:] or ["sqlite", "trac"]:
        for profile, condition in [
            ("reader", "normal"),
            ("reader", "expiry"),
            ("analyst", "normal"),
        ]:
            trial(source, root / f"{app}-{profile}-{condition}", app, profile, condition)
