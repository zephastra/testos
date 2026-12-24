"""Owner-side acceptance exercise. The CLI receives a running URL and no Podman access."""

import argparse
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from time import monotonic

from testos_cli.local_retest import read, write
from testos_cli.project_scan import fingerprint as sha
from testos_cli.spa import verified_record
from testos_cli.spa_storage import valid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_spa import suggest  # noqa:E402
from directus_lab import pod  # noqa:E402
from single_flow import LABS, laboratory, permissions  # noqa:E402


def access(lab, policy):
    columns = {name: set(cols) for name, cols in policy["columns"].items()}
    streams = policy["streams"]
    for info in streams.values():
        keys = columns.setdefault(info["table"], set())
        keys.update([info["order"], info["where"][0], *info["columns"]])
        for local, parent, remote in info.get("links", []):
            keys.add(local)
            columns.setdefault(streams[parent]["table"], set()).add(remote)
    grants = []
    for table, fields in columns.items():
        assert valid(table) and all(map(valid, fields))
        names = ",".join(f'"{name}"' for name in sorted(fields))
        grants.append(f'GRANT SELECT ({names}) ON public."{table}" TO testos_observer;')
    lab.sql(" ".join(grants))


def command(env, *args):
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "from testos_cli.main import app; app()",
            *map(str, args),
        ],
        env=env,
        capture_output=True,
        timeout=250,
    )
    if result.returncode:
        print(
            "CLI stopped",
            args[0],
            result.returncode,
            result.stderr.decode(errors="replace")[-650:],
            flush=True,
        )
        raise RuntimeError("Attachment failed")
    return json.loads(result.stdout)


def check(folder, case, replay):
    asset, scope = permissions(case)
    _, broken, clean_pin, fault_pin = LABS[asset["environment"]]
    lab = laboratory(asset)
    lab.expose_pg = True
    folder.mkdir(parents=True)
    started = monotonic()
    summary = {}
    with lab.deployed():
        infra = pod("pod", "inspect", "--format", "{{.InfraContainerID}}", lab.name)
        port = int(pod("port", infra, "5432/tcp").split(":")[-1])
        password = secrets.token_hex(24)
        lab.sql(f"CREATE ROLE testos_observer LOGIN PASSWORD '{password}';")
        env = os.environ.copy()
        env["TESTOS_TRIAL_SESSION"] = json.dumps(
            dict(identity=asset["identity"], password=lab.password, bearer=lab.token)
        )
        env["TESTOS_TRIAL_DB"] = f"postgresql://testos_observer:{password}@127.0.0.1:{port}/testos"
        settings = dict(
            target=lab.origin,
            policy="policy.json",
            session="env:TESTOS_TRIAL_SESSION",
            database="env:TESTOS_TRIAL_DB",
            recovery="external",
        )
        prior = None
        for stage in ["original", "fault", "retest"]:
            path = folder / stage
            path.mkdir()
            plan_dir = path / "draft"
            fault = stage == "fault"
            columns = asset["columns"] or read(HERE / "attachment_columns.json")[case]
            policy = dict(
                scope=scope.model_dump(mode="json"),
                action=asset["permissions"]["rehearsal_label"],
                auth=asset["auth"],
                revision=fault_pin if fault else clean_pin,
                columns=columns,
                preserved=asset["preserved"],
                streams=asset["streams"],
                expected=asset["expected"],
            )
            write(path / "policy.json", policy)
            write(path / "connection.json", settings)
            access(lab, policy)
            lab.start(source=broken(lab) if fault else None)
            mark = monotonic()
            if prior is None:
                print("Owner ready", case, round(mark - started, 2), flush=True)
                write(
                    folder / "preparation.json",
                    dict(
                        owner_s=round(mark - started, 2), selection="replay" if replay else "codex"
                    ),
                )
            print("Running", stage, flush=True)

            def attach(*args, path=path, plan_dir=plan_dir):
                return command(env, "spa-attach", path / "connection.json", plan_dir, *args)

            try:
                assert lab.revision() == policy["revision"]
                if prior is None:
                    write(
                        path / "unconfirmed.json",
                        {k: v for k, v in policy.items() if k != "preserved"},
                    )
                    write(path / "reference.json", dict(settings, policy="unconfirmed.json"))
                    candidate = command(
                        env, "spa-attach", path / "reference.json", path / "reference"
                    )
                    assert candidate["status"] == "REVIEW_BASELINE" and candidate["writes"] == 0
                    assert candidate["preserved"] == asset["preserved"]
                    assert attach()["status"] == "CHOOSE"
                    packet = read(plan_dir / "offer.json")
                    print("Current offer", sha(packet), flush=True)
                    if replay:
                        previous_setup = replay.resolve() / "original/setup"
                        assert read(previous_setup / "packet.json") == packet
                        suggest(
                            path, "setup", packet, False, read(previous_setup / "proposal.json")
                        )
                    else:
                        suggest(path, "setup", packet, True, None)
                    draft = attach("--selection", path / "setup/proposal.json")
                else:
                    draft = attach("--reuse", prior)
                info = command(env, "spa-draft", plan_dir)
                assert info["digest"] == draft["digest"] and info["status"] == "DRAFT"
                actual = read(plan_dir / "draft.json")
                plan = actual["plan"]
                # Compare to separately approved synthetic boundaries before dispatch.
                assert plan["before"] == asset["before"] and plan["changes"] == scope.changes
                assert plan["method"] == scope.method and plan["endpoint"] == scope.endpoint
                assert plan["submit"] == policy["action"] and plan["status"] == scope.status
                assert plan["projections"] == dict(
                    preserved=[asset["preserved"]] * 2,
                    **{k: [sha([]), sha(v)] for k, v in asset["expected"].items()},
                )
                assert set(plan["reads"]) <= set(scope.reads)
                if prior is not None:
                    previous = read(prior / "draft.json")
                    assert previous["plan"] == plan and previous["choice"] == actual["choice"]
                    assert draft["digest"] != sha(previous)
                assert lab.revision() == policy["revision"]
                elapsed = round(monotonic() - mark, 2)
                print("Reviewed", stage, elapsed, draft["digest"], flush=True)
                pending = attach("--approve", draft["digest"])
                write(path / "pending-receipt.json", pending)
                assert pending["writes"] == 1
                assert pending["result"]["gate"] != "PASS"
                mismatch = attach("--verify", pending["digest"])
                write(path / "pre-recovery.json", mismatch)
                assert mismatch["status"] == "RESTORE_MISMATCH"
            finally:
                restored = lab.restore()
                write(path / "owner-recovery.json", dict(restored=restored, seed=lab.seed))
                print("Owner recovery", restored, flush=True)
            access(lab, policy)
            result = attach("--verify", pending["digest"])
            assert result["status"] == "VERIFIED"
            record = verified_record(plan_dir / "run/edit.json", result["digest"])
            assert record["pending"] == pending["digest"]
            assert (
                command(env, "spa-result", plan_dir / "run/edit.json", result["digest"])["result"]
                == record["result"]
            )
            failed = [k for k, v in record["result"]["checks"].items() if v != "PASS"]
            assert failed == ([asset["fault"]] if fault else [])
            gate = record["result"]["gate"]
            assert gate == ("BLOCK" if fault else "PASS")
            summary[stage] = dict(
                record=result["digest"],
                gate=gate,
                failed=failed,
                approval=draft["digest"],
                reused=draft["reused"],
                review_s=elapsed,
                total_s=round(monotonic() - mark, 2),
                restored=restored,
            )
            write(path / "result.json", summary[stage])
            print(stage, summary[stage], flush=True)
            prior = plan_dir
    write(folder / "summary.json", summary)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=("task", "organization"))
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--approved-codex", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    check(args.folder.resolve(), args.case, args.replay)
