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


def record_page(path, lab, policy, asset):
    """Owner records one existing approved view. The candidate builder sees no legacy policy."""
    from urllib.parse import urlsplit

    from testos_cli.spa import events
    from testos_cli.spa_attach import chromium
    from testos_cli.spa_connection import Policy
    from testos_cli.spa_intake import inspect_controls

    owner = Policy.model_validate_json(json.dumps(policy))
    scope = owner.scope
    recording = []

    def record(request):
        if request.url.startswith(lab.origin + "/"):
            # Deliberately omit payload, headers, query and cookies even for a disposable fixture.
            recording.append(
                dict(
                    request=dict(
                        method=request.method, url=lab.origin + urlsplit(request.url).path
                    ),
                    _resourceType=request.resource_type,
                )
            )

    class Recorder:
        def new_context(self, **kwargs):
            context = browser.new_context(**kwargs)
            context.on("request", record)
            return context

    ev = events()
    with chromium() as browser:
        observed, _ = inspect_controls(Recorder(), lab, scope, asset["identity"], ev)
    assert not ev["writes"] and not ev["denied"] and not ev["gaps"]
    write(path / "recording.har", dict(log=dict(entries=recording)))
    return scope, observed, recording, ev


def bootstrap(env, path, lab, policy, asset, mode, case, replay):
    from testos_cli.spa_connection import Policy

    owner = Policy.model_validate_json(json.dumps(policy))
    scope, observed, recording, ev = record_page(path, lab, policy, asset)
    checks = dict(streams=policy["streams"], expected=policy["expected"])
    options = []
    if mode == "reuse":
        write(path / "checks.json", checks)
    if mode == "assist":
        goals = read(HERE / "event_goals.json")[case]
        write(
            path / "goal.json",
            dict(before=scope.before, changes=scope.changes, events=goals["events"]),
        )
        public = {k: observed["offer"][k] for k in ("fields", "buttons")}
        write(path / "controls.json", public)
        options = ["--controls", path / "controls.json", "--goal", path / "goal.json"]
        for table in goals["journals"]:
            options += ["--journal-table", table]
    where = path / "intake"
    args = ["spa-policy", path / "connection.json", where]
    before = monotonic()
    result = command(
        env,
        *args,
        "--har",
        path / "recording.har",
        "--page",
        scope.page,
        "--assets",
        scope.assets,
        "--grants",
        *options,
        *(("--checks", path / "checks.json") if mode == "reuse" else ()),
        *(arg for name in scope.tables for arg in ("--table", name)),
    )
    if mode == "assist":
        assert result["status"] == "CHOOSE" and result["writes"] == 0
        packet = read(where / "offer.json")
        assert set(packet) == {
            "offer",
            "fields",
            "buttons",
            "change",
            "tables",
            "events",
            "journals",
        }
        assert all(field["label"] in scope.labels for field in packet["fields"])
        assert set(packet["buttons"].values()) <= set(scope.labels)
        assert set(packet["change"]) == set(scope.changes)
        assert {k: set(v) for k, v in packet["tables"].items()} == {
            k: set(v) for k, v in owner.columns.items()
        }
        allowed = {}
        for stream in owner.streams.values():
            allowed[stream.table] = {
                stream.order,
                stream.where[0],
                *stream.columns,
                *(link[0] for link in stream.links),
            }
        assert {k: set(v) for k, v in packet["journals"].items()} == allowed
        if replay:
            prior = replay.resolve() / "original/policy"
            assert read(prior / "packet.json") == packet
            suggest(path, "policy", packet, False, read(prior / "proposal.json"))
        else:
            suggest(path, "policy", packet, True, None)
        result = command(env, *args, "--proposal", path / "policy/proposal.json")
    assert result["status"] == "DRAFT" and not (path / "policy.json").exists()
    sheet = read(where / "review.json")
    suggestion = sheet["policy"]
    assert set(suggestion["scope"]["reads"]) <= set(scope.reads)
    assert {k: set(v) for k, v in suggestion["columns"].items()} == {
        k: set(v) for k, v in owner.columns.items()
    }
    # This comparison fills the remaining declarations from the original independent trial.
    # Keep the generated values, including column order, and check semantic equivalence.
    if mode == "blank":
        assert suggestion["expected"] is None and suggestion["streams"] is None
        suggestion.update(checks)
    if mode == "assist":
        assert suggestion["action"] == policy["action"]
        assert set(suggestion["scope"]["labels"]) == set(scope.labels)
        assert suggestion["streams"] == {
            k: v.model_dump(mode="json") for k, v in owner.streams.items()
        }
        assert sha(suggestion["expected"]) == sha(owner.expected)
    else:
        assert all(sha(suggestion[k]) == sha(v) for k, v in checks.items())
    remaining = sorted(set(scope.reads) - set(suggestion["scope"]["reads"]))
    for name, value in policy["scope"].items():
        if name == "reads":
            suggestion["scope"]["reads"] += remaining
        elif mode == "assist" and name == "labels":
            continue
        elif suggestion["scope"].get(name) is None:
            suggestion["scope"][name] = value
        else:
            assert suggestion["scope"][name] == value
    for key in ("action", "auth", "revision", "preserved"):
        if suggestion.get(key) is None:
            suggestion[key] = policy[key]
    (where / "review.json").write_text(json.dumps(sheet, indent=2), encoding="utf8")
    reviewed = command(env, *args, "--review")
    assert reviewed["status"] == "REVIEW" and not (path / "policy.json").exists()
    exported = command(env, *args, "--accept", reviewed["digest"])
    assert exported["status"] == "EXPORTED"
    actual = read(path / "policy.json")
    normalized = Policy.model_validate_json(json.dumps(actual))
    assert (
        normalized.model_copy(
            update=dict(
                columns=owner.columns,
                scope=normalized.scope.model_copy(
                    update=dict(reads=scope.reads, labels=scope.labels)
                ),
            )
        )
        == owner
    )
    assert set(normalized.scope.reads) == set(scope.reads)
    if mode == "assist":
        assert set(normalized.scope.labels) == set(scope.labels)
    else:
        assert normalized.scope.labels == scope.labels
    report = dict(
        journal_input=mode,
        counts=exported["counts"],
        extra_reads=len(remaining),
        draft_and_review_s=round(monotonic() - before, 2),
        recorded=len(recording),
        preparation_writes=len(ev["writes"]),
    )
    write(path / "intake-summary.json", report)
    print("Policy", report, flush=True)
    return actual


def from_goal(env, path, case, policy, settings, replay, recording=None):
    """Provide a ceiling and independent baseline, never labels, control IDs or assertions."""
    goal = read(HERE / "edit_goals.json")[case]
    ceiling = {k: v for k, v in policy["scope"].items() if k not in ("labels", "before", "changes")}
    ceiling.update(
        connection=settings,
        auth=policy["auth"],
        preserved=policy["preserved"],
        revision=policy["revision"],
        journals={k: v["table"] for k, v in policy["streams"].items()},
    )
    if recording:
        owner = {
            k: v
            for k, v in ceiling.items()
            if k
            not in {"page", "reads", "suppress", "login_path", "sign_in", "connection", "assets"}
        }
        write(recording / "owner.json", owner)
        args = [
            "spa-scope",
            recording / "owner.json",
            recording / "recording.har",
            settings["target"] + ceiling["page"],
            path / "grant.json",
        ]
        preview = command(env, *args)
        assert preview["status"] == "REVIEW" and not (path / "grant.json").exists()
        candidate = preview["grant"]
        assert set(candidate["reads"]) <= set(ceiling["reads"])
        assert dict(candidate, reads=ceiling["reads"]) == ceiling
        write(recording / "preview.json", preview)
        assert command(env, *args, "--approve", preview["digest"])["status"] == "EXPORTED"
        assert read(path / "grant.json") == candidate
        print("Owner scope", preview["counts"], flush=True)
    else:
        write(path / "grant.json", ceiling)
    args = ["spa-start", path, "--grant", path / "grant.json"]
    result = command(env, *args, "--target", settings["target"] + ceiling["page"], "--goal", goal)
    assert result["status"] == "CHOOSE" and result["writes"] == 0
    packet = read(path / "offer.json")
    assert set(packet) == {
        "goal",
        "offer",
        "fields",
        "buttons",
        "tables",
        "journals",
        "fields_available",
        "event_order",
    }
    assert all(k["label"] in policy["scope"]["labels"] for k in packet["fields"])
    assert all(
        v not in json.dumps(packet)
        for v in [
            settings["target"],
            *policy["scope"]["before"].values(),
            *policy["scope"]["changes"].values(),
        ]
    )
    assert {k: set(v) for k, v in packet["tables"].items()} == {
        k: set(v) for k, v in policy["columns"].items()
    }
    if replay:
        previous = replay.resolve() / "original/start"
        assert read(previous / "packet.json") == packet
        suggest(path, "start", packet, False, read(previous / "proposal.json"))
    else:
        suggest(path, "start", packet, True, None)
    result = command(env, *args, "--review")
    assert 3 <= len(result["rules"]) <= 5 and all(isinstance(x, str) for x in result["rules"])
    assert result["status"] == "REVIEW" and result["writes"] == 0
    actual = read(path / "details.json")
    from testos_cli.spa_connection import Policy

    expected = Policy.model_validate_json(json.dumps(policy)).model_dump(mode="json")
    assert set(actual["scope"]["labels"]) <= set(expected["scope"]["labels"])
    assert actual["action"] == expected["action"]
    if recording:
        assert actual["scope"]["reads"] == candidate["reads"]
        expected["scope"]["reads"] = candidate["reads"]
    # Compare every rule and boundary to the separately approved original before rehearsal.
    assert {k: set(v) for k, v in actual["columns"].items()} == {
        k: set(v) for k, v in expected["columns"].items()
    }
    compared = actual | {
        "columns": expected["columns"],
        "scope": actual["scope"] | {"labels": expected["scope"]["labels"]},
    }
    assert sha(compared) == sha(expected), "Independent policy differs"
    print("Operator review", len(result["rules"]), result["owner_grant_values"], flush=True)
    draft = command(env, *args, "--accept", result["digest"])
    assert draft["writes"] == 0 and draft["status"] == "DRAFT"
    return actual, draft


def check(folder, case, replay, policy_trial):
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
        generated = None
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
            draft_policy = policy_trial and prior is None
            if not draft_policy:
                if generated is not None:
                    policy = dict(generated, revision=policy["revision"])
                write(path / "policy.json", policy)
            if not (policy_trial in ("start", "scope") and prior is None):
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
                if prior is None and policy_trial in ("start", "scope"):
                    recording = None
                    if policy_trial == "scope":
                        recording = folder / "scope"
                        recording.mkdir()
                        record_page(recording, lab, policy, asset)
                    generated, draft = from_goal(
                        env, path, case, policy, settings, replay, recording
                    )
                    policy = generated
                elif prior is None:
                    if draft_policy:
                        generated = bootstrap(
                            env, path, lab, policy, asset, policy_trial, case, replay
                        )
                        policy = generated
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
                    if policy_trial == "assist":
                        choice = read(path / "intake/selection.json")
                        proposal = read(path / "policy/proposal.json")
                        assert choice == {k: proposal[k] for k in choice}
                        assert packet["buttons"][choice["submit"]] == policy["action"]
                        assert set(packet["change"]) == set(choice["fields"])
                        suggest(path, "setup", packet, False, choice)
                    elif replay:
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
    parser.add_argument("--policy-trial", choices=("reuse", "blank", "assist", "start", "scope"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--approved-codex", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    check(args.folder.resolve(), args.case, args.replay, args.policy_trial)
