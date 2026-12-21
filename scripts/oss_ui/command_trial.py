"""Test the unmodified Trac filter with three distinct, operator-reviewed assertions."""

import json
import subprocess
import sys
from pathlib import Path

from testos_cli.ui_map import command_draft, load_map
from testos_cli.ui_tour import execute, pin_map
from testos_gui.tour import Tour


def run(home, output):
    output.mkdir()
    args = [
        home / "env/Scripts/python.exe",
        "-I",
        "-B",
        Path(__file__).with_name("role_host.py"),
        "trac",
        "analyst",
        output / "instance",
        home / "before/trac/index.json",
        "normal",
        "0",
    ]
    with subprocess.Popen(args, stdout=subprocess.PIPE, text=True) as process:
        try:
            site = json.loads(process.stdout.readline())
            assert "/query" in site["pages"]
            plan, _ = pin_map(
                Tour(
                    origin=f"http://127.0.0.1:{site['port']}",
                    discover=True,
                    explore="state-v1",
                    data_revision="synthetic-v1",
                    pages=["/query"],
                    session=dict(role="analyst", routes=["/query"]),
                    assets=site["assets"],
                )
            )
            rows = {}

            def check(label, current):
                folder, _, sha = execute(current, output, "", allow_session=True)
                saved, data = load_map(folder, sha)
                assert saved == current
                counts = json.loads((output / "instance/counts.json").read_bytes())
                assert counts["unexpected"] == 0 and counts["refused"] == 0
                state = data["runs"][0]["nodes"][0]["state"]
                rows[label] = dict(
                    id=folder.name,
                    sha=sha,
                    plan=data["plan_hash"],
                    status=data["status"],
                    gaps=data["gaps"],
                    checks=state.get("checks", []),
                    requests=counts,
                )
                (output / "index.json").write_text(json.dumps(rows, indent=2))
                print(label, data["status"], data["coverage"], data["gaps"], flush=True)
                return state

            choices = [json.loads(c) for c in check("discover", plan)["candidates"]]
            base = next(c for c in choices if c["test_id"] == "select-25")

            def select(**change):
                return Tour.model_validate(dict(plan.model_dump(), toggles=[dict(base, **change)]))

            # The first enabled field is CC. The filter must add its own editable input.
            # A similarly shaped new row for another property is insufficient.
            controls = check("persistence", select())
            assert controls["checks"][0]["result"] == "FAIL"
            assert controls["checks"][0]["control_delta"] == 3
            for name, target in [
                ("wrong_target", "0_description"),
                ("command", "0_cc"),
                ("repeat", "0_cc"),
            ]:
                specific = select(
                    expect="command",
                    effect=dict(
                        source="filter_contract_v1", option="cc", target=target, kind="text"
                    ),
                )
                previous = rows["persistence"]
                request = dict(
                    path=base["path"],
                    test_id=base["test_id"],
                    effect=specific.toggles[0].effect.model_dump(),
                )
                draft, meta = command_draft(
                    *load_map(output / previous["id"], previous["sha"]), request
                )
                assert draft == specific and meta["execution"] == "NOT_RUN"
                result = check(name, specific)
                assert result["fresh_state"]
                assert result["checks"][0]["result"] == (
                    "FAIL" if name == "wrong_target" else "PASS"
                )
            assert rows["command"]["plan"] == rows["repeat"]["plan"]
            assert len({r["plan"] for r in rows.values()}) == 4
        finally:
            if process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Requires checks enabled")
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
