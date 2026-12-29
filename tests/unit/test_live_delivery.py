import json
from types import SimpleNamespace

import pytest
from test_check_pack import link as link
from testos_cli import check_pack, flow_observer
from testos_cli import live_delivery as live
from testos_cli.delivery_check import SOURCES, Expected, observe, verdict
from testos_cli.local_retest import write
from typer import Exit


def sample(*values):
    return {s: [Expected(op=1, value=x) for x in values] for s in SOURCES}


def run(monkeypatch, frames, times=(0, 100, 200, 300)):
    clock = iter([times[0], *(ms for ms in times[1:] for _ in range(2))])
    monkeypatch.setattr(
        live,
        "time",
        SimpleNamespace(monotonic_ns=lambda: next(clock) * 1000000, sleep=lambda _: None),
    )
    rows = iter(frames)
    ready = []
    observation, stats = live.monitor(lambda: next(rows), 300, 100, lambda: ready.append(True))
    assert ready == [True]
    assert stats["samples"] == 3
    return observation


def test_capture_refresh_and_retry(monkeypatch):
    for retry in (True, False):
        final = sample(17)
        if retry:
            final["worker"] *= 2
        obs = run(
            monkeypatch, [sample(), dict(sample(17), cache=sample(0)["cache"]), sample(17), final]
        )
        assert obs.cache.events[0].at_ms == 200
        facts = observe(
            dict(operations=[dict(op=1, value=17)], deadline_ms=300), obs.model_dump(), 0
        )
        assert verdict(facts) == ("BLOCK" if retry else "PASS")
        assert facts["sources"]["worker"]["duplicate"] == int(retry)


def test_no_complete_sample_on_gap(monkeypatch):
    for frames in ([sample(1)], [sample(), {}], [sample(), sample(1), sample()]):
        with pytest.raises(ValueError):
            run(monkeypatch, frames)
    with pytest.raises(live.ObservationGap, match="gap") as exc:
        run(monkeypatch, [sample(), sample(17)], (0, 800))
    assert (exc.value.sample, exc.value.gap_ms, exc.value.limit_ms) == (1, 800, 750)


def test_pair_shapes():
    assert live.redis_rows([b"[1,17]"], b"[[1,17]]") == dict(
        message=[Expected(op=1, value=17)], cache=[Expected(op=1, value=17)]
    )
    for queue, cache in [(b"", b""), ([], []), ([b"[true,2]"], b""), ([], b"[1,17]"), ([], b"{}")]:
        with pytest.raises(ValueError):
            live.redis_rows(queue, cache)


def test_observation_window_rechecks_every_snapshot_and_closes(monkeypatch):
    from contextlib import nullcontext

    events = []
    cfg = SimpleNamespace(query=lambda: "projection", engine="postgresql", tables={"a": ["id"]})
    cursor = SimpleNamespace(execute=events.append, fetchone=lambda: ("{}",))
    db = SimpleNamespace(cursor=lambda: nullcontext(cursor), close=lambda: events.append("close"))

    def connect(*args):
        events.append("connect")
        return db

    reader = SimpleNamespace(
        connect=connect, transaction=lambda cur: cur.execute("read_only"), projection=lambda q: q
    )
    monkeypatch.setattr(flow_observer, "reader", lambda _: reader)
    monkeypatch.setattr(flow_observer, "password", lambda _: "first")
    monkeypatch.setattr(flow_observer, "metadata", lambda *args: ({}, {}))
    schema = flow_observer.fingerprint([cfg.engine, cfg.tables])
    monkeypatch.setattr(flow_observer.sql, "parse", lambda *args: (schema, None, []))
    with flow_observer.capture_window(cfg) as sample:
        sample()
        sample()
        monkeypatch.setattr(flow_observer, "password", lambda _: "different")
        with pytest.raises(ValueError, match="Cannot verify"):
            sample()
    assert events == ["connect", *(["read_only", "projection", "ROLLBACK"] * 2), "close"]


def test_last_read_must_start_after_deadline(monkeypatch):
    # A slow read can straddle the cutoff. A duplicate visible only after it still counts.
    ticks = iter([0, 10, 250, 280, 320, 320, 380])
    monkeypatch.setattr(
        live,
        "time",
        SimpleNamespace(monotonic_ns=lambda: next(ticks) * 1000000, sleep=lambda _: None),
    )
    snapshots = iter(
        [sample(), sample(17), sample(17), dict(sample(17), worker=sample(17, 17)["worker"])]
    )
    obs, stats = live.monitor(lambda: next(snapshots), 300, 50, lambda: None)
    assert stats["samples"] == 3
    assert [event.at_ms for event in obs.worker.events] == [250, 380]


def test_independent_sources():
    endpoint = dict(user="reader", password_file="unused", port=6381)
    fields = dict(
        format="delivery-sources/1",
        interval_ms=100,
        message=dict(endpoint, mode="queue", key="testos:msgs"),
        cache=dict(endpoint, mode="eventual", key="testos:view"),
        database=dict(table="a", op="id", value="qty"),
        worker=dict(table="b", op="id", value="qty"),
    )
    live.Sources.model_validate(fields)
    for change in [
        dict(worker=fields["database"]),
        dict(cache=dict(fields["cache"], key="testos:msgs")),
        dict(cache=dict(fields["cache"], user="default")),
    ]:
        with pytest.raises(ValueError):
            live.Sources.model_validate({**fields, **change})


def test_preview_is_read_only_and_pins_target(link, monkeypatch, capsys, tmp_path):
    root = link.bound_project()
    profile = tmp_path / "profile.json"
    rule = dict(
        method="delivery_trace",
        limit=0,
        reference=dict(operations=[dict(op=1, value=17)], deadline_ms=1200),
    )
    (root / check_pack.NAME).write_text(json.dumps(dict(format="testos-checks/1", checks=[rule])))
    endpoint = dict(user="reader", password_file=str(tmp_path / "private-path"), port=6381)
    write(
        profile,
        dict(
            format="delivery-sources/1",
            interval_ms=100,
            message=dict(endpoint, mode="queue", key="testos:msgs"),
            cache=dict(endpoint, mode="eventual", key="testos:view"),
            database=dict(table="a", op="id", value="qty"),
            worker=dict(table="b", op="id", value="qty"),
        ),
    )
    mock = SimpleNamespace(
        database="test",
        engine="postgresql",
        user="reader",
        port=15555,
        tables=dict(a=["id", "qty"], b=["id", "qty"]),
        model_dump=lambda: {"mock": True},
    )
    monkeypatch.setattr(flow_observer, "configured", lambda root: mock)
    monkeypatch.setattr(flow_observer, "reader", lambda db: None)
    monkeypatch.setattr(live, "collect", lambda *a: pytest.fail("unexpected read"))
    dest = tmp_path / "result"
    live.capture_delivery(profile, dest, link.root)
    raw = capsys.readouterr().out
    assert "private-path" not in raw and not dest.exists()
    digest = json.loads(raw)["digest"]
    with pytest.raises(Exit):
        live.capture_delivery(profile, tmp_path / "elsewhere", link.root, approve=digest)
    profile.write_text(profile.read_text().replace("testos:msgs", "testos:another"))
    with pytest.raises(Exit):
        live.capture_delivery(profile, dest, link.root, approve=digest)
    assert not dest.exists()


def test_retained_audit_counts_are_not_operation_identity(monkeypatch):
    from testos_cli.connection import trace_findings

    obs = run(monkeypatch, [sample(), sample(17), sample(17), sample(17)]).model_dump()
    rule = dict(operations=[dict(op=1, value=17)], deadline_ms=300, retained=["rabbitmq", "kafka"])
    with pytest.raises(ValueError):
        observe(rule, obs, 0)
    obs["retained"] = {k: dict(before=0, after=1) for k in rule["retained"]}
    assert verdict(observe(rule, obs, 0)) == "PASS"
    obs["retained"]["kafka"]["after"] = 2
    facts = observe(rule, obs, 0)
    assert verdict(facts) == "BLOCK"
    assert trace_findings(facts)["sources"] == {"kafka": ["retained_count_mismatch"]}
    obs["retained"]["kafka"].update(before=1, after=1)
    assert verdict(observe(rule, obs, 0)) == "INCONCLUSIVE"
    obs["retained"]["kafka"]["before"] = 0
    obs["cache"]["events"][0]["value"] = 42
    assert verdict(observe(rule, obs, 0)) == "BLOCK"


def test_sources_preview_is_private_and_bound(link, tmp_path, monkeypatch, capsys):
    from testos_cli import async_observation
    from testos_cli import delivery_draft as draft

    root = link.bound_project()
    rule = dict(
        method="delivery_trace",
        limit=0,
        reference=dict(operations=[dict(op=1, value=17)], deadline_ms=1200),
    )
    (root / check_pack.NAME).write_text(json.dumps(dict(format="testos-checks/1", checks=[rule])))
    tables = dict(alpha=["first", "qty"], beta=["position", "count"])
    monkeypatch.setattr(
        flow_observer,
        "configured",
        lambda root: SimpleNamespace(tables=tables, model_dump=lambda: tables),
    )
    monkeypatch.setattr(
        async_observation,
        "configured",
        lambda root, mode: async_observation.Endpoint(
            mode=mode, user="reader", port=15999, key="testos:" + mode, password_file="private-file"
        ),
    )
    info = link.inspect_project()["guide"]["delivery_sources"]
    positions = [1, 1, 2, 2, 1, 2]
    args = dict(objective="delivery_sources", asset=info["asset"], operations=positions)
    reply = link.propose_test_plan(**args)
    assert reply["status"] == "CONFIG_PREVIEW"
    assert not any(
        s in json.dumps([info, reply]) for s in ("alpha", "private-file", "reader", "15999")
    )
    for bad in (
        [1, 1, 2, 1, 1, 2],
        [1, 1, 1, 2, 1, 2],
        [1, 1, 2, 2, 1, 3],
        [True, 1, 2, 2, 1, 2],
        positions[:-1],
    ):
        assert link.propose_test_plan(**dict(args, operations=bad))["status"] == "NEEDS_INPUT"
    dest = tmp_path / "new-profile.json"
    from test_agent_review import suggest

    draft.delivery_labels(link.root)
    preview = json.loads(capsys.readouterr().out)
    assert "labels" not in info
    draft.delivery_labels(link.root, preview["digest"])
    capsys.readouterr()
    exposed = link.inspect_project()["guide"]["delivery_sources"]
    assert exposed["labels"][0]["table"] == "alpha"
    assert "private-file" not in json.dumps(exposed)
    with monkeypatch.context() as local:
        issued = json.loads((link.root / "delivery-labels.json").read_text())["issued"]
        local.setattr(draft, "time", SimpleNamespace(time=lambda: issued + 1801))
        assert "labels" not in link.inspect_project()["guide"]["delivery_sources"]
    tables["alpha"].reverse()
    assert "labels" not in link.inspect_project()["guide"]["delivery_sources"]
    tables["alpha"].reverse()
    suggest(link, **args)
    assert not (link.root / "suggestion.json").exists()
    draft.draft_delivery(dest, link.root, suggested=True)
    choice = json.loads(capsys.readouterr().out)
    assert not dest.exists() and choice["sources"]["worker"]["table"] == "beta"
    draft.delivery_labels(link.root, revoke=True)
    capsys.readouterr()
    assert "labels" not in link.inspect_project()["guide"]["delivery_sources"]
    wrong = tmp_path / "wrong-path.json"
    with pytest.raises(Exit):
        draft.draft_delivery(wrong, link.root, approve=choice["digest"], suggested=True)
    assert not wrong.exists()
    capsys.readouterr()
    draft.draft_delivery(dest, link.root, approve=choice["digest"], suggested=True)
    assert json.loads(capsys.readouterr().out)["execution"] == "NOT_RUN"
    assert json.loads(dest.read_text())["worker"]["table"] == "beta"
    dest = tmp_path / "manual-profile.json"
    draft.draft_delivery(dest, link.root, "1,1,2,2,1,2", info["asset"])
    result = capsys.readouterr().out
    assert not dest.exists() and "private-file" not in result
    tables["alpha"].reverse()
    with pytest.raises(Exit):
        draft.draft_delivery(
            dest, link.root, "1,1,2,2,1,2", info["asset"], json.loads(result)["digest"]
        )
    assert not dest.exists()
