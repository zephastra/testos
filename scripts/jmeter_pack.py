"""Build a local latency check pack from two completed JTL or OTLP/gRPC exports."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from testos_driver_sdk.check_pack import CheckPack

Row = dict[str, Any]


def read(path: Path, maximum: int) -> bytes:
    if not path.is_file() or path.absolute() != path.resolve(strict=True):
        raise ValueError("Use a local regular file")
    with path.open("rb") as source:
        data = source.read(maximum + 1)
    if not data or len(data) > maximum:
        raise ValueError("Missing or oversized input")
    return data


def unique(pairs: list[tuple[str, Any]]) -> Row:
    doc = dict(pairs)
    if len(doc) != len(pairs):
        raise ValueError("Duplicate field")
    return doc


def samples(data: bytes, counts: dict[str, int]) -> dict[str, list[tuple[int, bool]]]:
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    if len(set(header)) != len(header) or not {"label", "elapsed", "success"} <= set(header):
        raise ValueError("Expected unique JTL headers with label, elapsed and success")
    groups: dict[str, list[tuple[int, bool]]] = defaultdict(list)
    for row in reader:
        sample = dict(zip(header, row, strict=True))
        name = sample["label"]
        if (
            name not in counts
            or sample.get("SampleCount", "1") != "1"
            or sample.get("ErrorCount", "0" if sample["success"] == "true" else "1")
            != ("0" if sample["success"] == "true" else "1")
            or len(groups[name]) >= counts[name]
            or not re.fullmatch(r"[0-9]{1,9}", sample["elapsed"])
            or sample["success"] not in {"true", "false"}
        ):
            raise ValueError("Unexpected or invalid JTL result")
        groups[name].append((int(sample["elapsed"]), sample["success"] == "true"))
    if {key: len(group) for key, group in groups.items()} != counts:
        raise ValueError("Incomplete sample counts")
    return groups


def grpc_samples(
    data: bytes, counts: dict[str, int], kind: int
) -> dict[str, list[tuple[int, bool]]]:
    """One reviewed OTLP/JSON export of only client or only server gRPC spans."""
    groups: dict[str, list[tuple[int, bool]]] = defaultdict(list)
    seen = set()
    try:
        decoded = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
        for resource in decoded["resourceSpans"]:
            for scope in resource["scopeSpans"]:
                for span in scope["spans"]:
                    trace, ident = span["traceId"], span["spanId"]
                    if any(
                        not re.fullmatch("[a-fA-F0-9]+", v) or len(v) != length or not int(v, 16)
                        for v, length in ((trace, 32), (ident, 16))
                    ):
                        raise ValueError("Missing span identity")
                    key = trace.lower(), ident.lower()
                    if key in seen or type(span["kind"]) is not int or span["kind"] != kind:
                        raise ValueError("Duplicate span or unexpected role")
                    seen.add(key)
                    attrs = unique([(a["key"], a["value"]) for a in span["attributes"]])
                    method = attrs["rpc.method"]["stringValue"]
                    status = attrs["rpc.status_code"]["stringValue"]
                    code = span.get("status", {}).get("code", 0)
                    if (
                        attrs["rpc.system.name"] != {"stringValue": "grpc"}
                        or method not in counts
                        or method == "_OTHER"
                        or len(groups[method]) >= counts[method]
                        or not re.fullmatch("[A-Z_]{2,64}", status)
                        or type(code) is not int
                        or code not in (0, 1, 2)
                        or span.get("droppedAttributesCount", 0) != 0
                    ):
                        raise ValueError("Incomplete gRPC observation")
                    start, end = span["startTimeUnixNano"], span["endTimeUnixNano"]
                    if (
                        any(not re.fullmatch("[0-9]{1,20}", v) for v in (start, end))
                        or not 0 < int(start) < int(end) < 2**64
                    ):
                        raise ValueError("Invalid span timing")
                    elapsed = (int(end) - int(start) + 999) // 1000
                    groups[method].append(
                        (elapsed, status == "OK" and code != 2 and "error.type" not in attrs)
                    )
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid OTLP export") from exc
    if {k: len(v) for k, v in groups.items()} != counts:
        raise ValueError("Incomplete span counts")
    return groups


def metric(rows: list[tuple[int, bool]], profile: str, scale: int = 1000) -> Row:
    # Nearest rank. Retain failures in the observed population.
    p95 = sorted(value for value, _ in rows)[(95 * len(rows) - 1) // 100]
    if p95 == 0:
        raise ValueError("Insufficient timing resolution")
    return dict(
        requests=len(rows),
        failed=sum(not success for _, success in rows),
        profile=profile,
        p95_us=p95 * scale,
        valid=True,
    )


def convert(
    profile: Path, baseline: Path, candidate: Path, output: Path, source: str = "jtl"
) -> Row:
    raw = read(profile, 16384)
    plan = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(plan, dict) or set(plan) != {"workload", "counts", "growth_percent"}:
        raise ValueError("Invalid workload profile")
    counts, limit = plan["counts"], plan["growth_percent"]
    if (
        not isinstance(plan["workload"], str)
        or not re.fullmatch(r"[a-f0-9]{64}", plan["workload"])
        or not isinstance(counts, dict)
        or not 1 <= len(counts) <= 8
        or not all(
            k.strip() and len(k) <= 128 and type(v) is int and 1 <= v <= 100000
            for k, v in counts.items()
        )
        or type(limit) is not int
        or not 0 <= limit <= 100
        or baseline.samefile(candidate)
    ):
        raise ValueError("Check reviewed workload, counts, limit and separate results")
    a, b = (read(path, 16 * 1024 * 1024) for path in (baseline, candidate))
    if source == "jtl":
        before, after = samples(a, counts), samples(b, counts)
        scale, algorithm = 1000, "nearest-rank/1"
    elif source in ("grpc-client", "grpc-server"):
        kind = 3 if source == "grpc-client" else 2
        before, after = grpc_samples(a, counts, kind), grpc_samples(b, counts, kind)
        scale, algorithm = 1, source + "/nearest-rank-us/1"
    else:
        raise ValueError("Unsupported source")
    rules, observed = [], []
    for name in sorted(counts):
        key = hashlib.sha256(
            json.dumps([plan["workload"], name, counts[name], algorithm]).encode()
        ).hexdigest()
        reference = metric(before[name], key, scale)
        if reference["failed"]:
            raise ValueError("Baseline contains failures")
        rules.append(dict(method="latency_trace", limit=limit, reference=reference))
        observed.append(metric(after[name], key, scale))
    pack = CheckPack.model_validate(dict(format="testos-checks/1", checks=rules))
    dest = output.absolute()
    if dest.resolve() != dest:
        raise ValueError("Choose a new local directory")
    dest.mkdir(mode=0o700)
    files = {f"observation-{i}.json": row for i, row in enumerate(observed, 1)}
    files["testos-checks.json"] = pack.model_dump()
    for file, value in files.items():
        with (dest / file).open("x", encoding="utf8") as stream:
            json.dump(value, stream, sort_keys=True)
    return dict(
        status="DRAFT",
        execution="NOT_RUN",
        release="UNDECIDED",
        checks=len(rules),
        workload_verified=False,
        inputs={
            name: hashlib.sha256(data).hexdigest()
            for name, data in zip(("profile", "baseline", "candidate"), (raw, a, b), strict=True)
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("jtl", "grpc-client", "grpc-server"), default="jtl")
    for option in ("profile", "baseline", "candidate", "output"):
        parser.add_argument("--" + option, required=True, type=Path)
    try:
        print(json.dumps(convert(**vars(parser.parse_args()))))
    except (OSError, ValueError, csv.Error, RecursionError):
        parser.error("Check workload, final exports, sample counts, baseline and new output path.")
