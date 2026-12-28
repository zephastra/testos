"""Build a local TestOS latency check pack from two completed JMeter CSV JTL exports."""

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
            or len(groups[name]) >= counts[name]
            or not re.fullmatch(r"[0-9]{1,9}", sample["elapsed"])
            or sample["success"] not in {"true", "false"}
        ):
            raise ValueError("Unexpected or invalid JTL result")
        groups[name].append((int(sample["elapsed"]), sample["success"] == "true"))
    if {key: len(group) for key, group in groups.items()} != counts:
        raise ValueError("Incomplete sample counts")
    return groups


def metric(rows: list[tuple[int, bool]], profile: str) -> Row:
    # Nearest rank. Retain failures in the observed population.
    p95 = sorted(value for value, _ in rows)[(95 * len(rows) - 1) // 100]
    if p95 == 0:
        raise ValueError("Insufficient timing resolution")
    return dict(
        requests=len(rows),
        failed=sum(not success for _, success in rows),
        profile=profile,
        p95_us=p95 * 1000,
        valid=True,
    )


def convert(profile: Path, baseline: Path, candidate: Path, output: Path) -> Row:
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
    before, after = samples(a, counts), samples(b, counts)
    rules, observed = [], []
    for name in sorted(counts):
        key = hashlib.sha256(
            json.dumps([plan["workload"], name, counts[name], "nearest-rank/1"]).encode()
        ).hexdigest()
        reference = metric(before[name], key)
        if reference["failed"]:
            raise ValueError("Baseline contains failures")
        rules.append(dict(method="latency_trace", limit=limit, reference=reference))
        observed.append(metric(after[name], key))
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
    for option in ("profile", "baseline", "candidate", "output"):
        parser.add_argument("--" + option, required=True, type=Path)
    try:
        print(json.dumps(convert(**vars(parser.parse_args()))))
    except (OSError, ValueError, csv.Error, RecursionError):
        parser.error(
            "Check workload, final CSV exports, sample counts, baseline and new output path."
        )
