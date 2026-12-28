"""External JTL producer and the same data-only SDK contract used by TestOS."""

import json
import runpy
from pathlib import Path

import pytest
from testos_cli import check_pack, trace_check

convert = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/jmeter_pack.py"))[
    "convert"
]
HEADER = "label,elapsed,success,URL\n"
PROFILE = {"workload": "f" * 64, "counts": {"private sampler": 20}, "growth_percent": 10}


def files(root, rows):
    profile, base, actual = (root / name for name in ["profile.json", "base.jtl", "actual.jtl"])
    profile.write_text(json.dumps(PROFILE))
    base.write_text(HEADER + "private sampler,100,true,private\n" * 20)
    actual.write_text(HEADER + rows)
    return profile, base, actual, root / "draft"


@pytest.mark.parametrize(
    "time,flag,gate", [(110, "true", "PASS"), (111, "true", "BLOCK"), (90, "false", "BLOCK")]
)
def test_jtl(tmp_path, time, flag, gate):
    rows = f"private sampler,{time},{flag},private\n" * 19 + "private sampler,500,true,private\n"
    paths = files(tmp_path, rows)
    report = convert(*paths)
    assert report["execution"] == "NOT_RUN" and not report["workload_verified"]
    root = paths[-1]
    rule = check_pack.manifest(root).checks[0]
    sample = json.loads(check_pack.file(root, 1).read_bytes())
    assert sample["p95_us"] == time * 1000
    scope = check_pack.capability(rule)
    assert trace_check.verdict(scope, trace_check.observe(scope, rule.reference, sample)) == gate
    assert "private" not in str(report) + str(rule) + str(sample)
    with pytest.raises(FileExistsError):
        convert(*paths)


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "private sampler,55,true,X\n" * 19,
        "unknown,100,true,X\n" * 20,
        "private sampler,0,true,X\n" * 20,
        "private sampler,7,unknown,X\n" * 20,
        "private sampler,7,true\n" * 20,
    ],
)
def test_missing_or_invalid_evidence(tmp_path, bad):
    paths = files(tmp_path, bad)
    with pytest.raises(ValueError):
        convert(*paths)
    assert not paths[-1].exists()


def test_aggregate_is_not_one_request(tmp_path):
    paths = files(tmp_path, "private sampler,100,true,X,3,1\n" * 20)
    paths[2].write_text(paths[2].read_text().replace("URL", "URL,SampleCount,ErrorCount"))
    with pytest.raises(ValueError):
        convert(*paths)


def spans():
    attrs = [
        dict(key=key, value=dict(stringValue=value))
        for key, value in [
            ("rpc.system.name", "grpc"),
            ("rpc.method", "private sampler"),
            ("rpc.status_code", "OK"),
        ]
    ]
    return [
        dict(
            kind=2,
            traceId="a" * 32,
            spanId=f"{i + 1:016x}",
            attributes=attrs,
            startTimeUnixNano="1",
            endTimeUnixNano="10002",
        )
        for i in range(20)
    ]


@pytest.mark.parametrize(
    "mode", ["ok", "error", "slow", "duplicate", "missing", "wrong_role", "partial"]
)
def test_otlp_grpc(tmp_path, mode):
    profile, base, candidate, dest = files(tmp_path, "")

    def export(path, events):
        path.write_text(json.dumps(dict(resourceSpans=[dict(scopeSpans=[dict(spans=events)])])))

    export(base, spans())
    events = spans()
    if mode == "error":
        events[0]["attributes"] = [
            *events[0]["attributes"][:2],
            dict(key="rpc.status_code", value=dict(stringValue="UNAVAILABLE")),
        ]
    elif mode == "slow":
        for event in events:
            event["endTimeUnixNano"] = "15000"
    elif mode == "duplicate":
        events[1] = events[0]
    elif mode == "missing":
        events[0].pop("attributes")
    elif mode == "wrong_role":
        events[0]["kind"] = 3
    elif mode == "partial":
        events.pop()
    export(candidate, events)
    if mode not in ("ok", "error", "slow"):
        with pytest.raises(ValueError):
            convert(profile, base, candidate, dest, "grpc-server")
        assert not dest.exists()
        return
    summary = convert(profile, base, candidate, dest, "grpc-server")
    rule = check_pack.manifest(dest).checks[0]
    sample = json.loads(check_pack.file(dest, 1).read_bytes())
    scope = check_pack.capability(rule)
    assert rule.reference["p95_us"] == 11
    assert trace_check.verdict(scope, trace_check.observe(scope, rule.reference, sample)) == (
        "PASS" if mode == "ok" else "BLOCK"
    )
    assert "private" not in str(summary) + str(rule) + str(sample)


def test_real_grpc_status_through_otlp(tmp_path):
    """Export client measurements of a loopback RPC. No remote service or collector."""
    import time
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4

    grpc = pytest.importorskip("grpc")
    proto = pytest.importorskip("opentelemetry.proto.trace.v1.trace_pb2")
    json_format = pytest.importorskip("google.protobuf.json_format")
    method = "sample.Echo/Read"
    profile, base, candidate, dest = files(tmp_path, "")
    profile.write_text(json.dumps(dict(PROFILE, counts={method: 1})))

    def read(value, context):
        if value == b"fail":
            context.abort(grpc.StatusCode.UNAVAILABLE, "synthetic")
        return b"ok"

    with ThreadPoolExecutor(max_workers=1) as pool:
        server = grpc.server(pool)
        handler = grpc.unary_unary_rpc_method_handler(read)
        server.add_generic_rpc_handlers(
            (grpc.method_handlers_generic_handler("sample.Echo", {"Read": handler}),)
        )
        port = server.add_insecure_port("127.0.0.1:0")
        server.start()
        try:
            with grpc.insecure_channel(
                f"127.0.0.1:{port}",
                options=(("grpc.enable_http_proxy", 0), ("grpc.enable_retries", 0)),
            ) as channel:
                call = channel.unary_unary("/" + method)
                for path, payload, expected in [
                    (base, b"control", "OK"),
                    (candidate, b"fail", "UNAVAILABLE"),
                ]:
                    start = time.time_ns()
                    try:
                        _, result = call.with_call(payload, timeout=3)
                        status = result.code()
                    except grpc.RpcError as exc:
                        status = exc.code()
                    end = time.time_ns()
                    assert status.name == expected
                    export = proto.TracesData()
                    span = (
                        export.resource_spans.add()
                        .scope_spans.add()
                        .spans.add(
                            trace_id=uuid4().bytes,
                            span_id=uuid4().bytes[:8],
                            kind=proto.Span.SPAN_KIND_CLIENT,
                            name=method,
                            start_time_unix_nano=start,
                            end_time_unix_nano=end,
                        )
                    )
                    for key, value in (
                        ("rpc.method", method),
                        ("rpc.system.name", "grpc"),
                        ("rpc.status_code", status.name),
                    ):
                        span.attributes.add(key=key).value.string_value = value
                    # OTLP/JSON uses hexadecimal IDs instead of protobuf's base64 bytes.
                    data = json_format.MessageToDict(export, use_integers_for_enums=True)
                    encoded = data["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
                    encoded.update(traceId=span.trace_id.hex(), spanId=span.span_id.hex())
                    path.write_text(json.dumps(data))
        finally:
            server.stop(0).wait(3)
    convert(profile, base, candidate, dest, "grpc-client")
    rule = check_pack.manifest(dest).checks[0]
    sample = json.loads(check_pack.file(dest, 1).read_bytes())
    scope = check_pack.capability(rule)
    assert sample["failed"] == 1 and rule.reference["failed"] == 0
    assert trace_check.verdict(scope, trace_check.observe(scope, rule.reference, sample)) == "BLOCK"


def test_bad_baseline_and_ambiguous_profile(tmp_path):
    profile, base, actual, dest = files(tmp_path, "private sampler,120,true,X\n" * 20)
    with pytest.raises(ValueError):
        convert(profile, base, base, dest)
    base.write_text(base.read_text().replace("true", "false", 1))
    with pytest.raises(ValueError):
        convert(profile, base, actual, dest)
    profile.write_text('{"growth_percent":0,' + json.dumps(PROFILE)[1:])
    with pytest.raises(ValueError, match="Duplicate"):
        convert(profile, base, actual, dest)
