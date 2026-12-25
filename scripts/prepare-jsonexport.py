"""Prepare a public jsonexport release and synthetic round-trip fixtures, without installing it."""

import argparse
import base64
import csv
import hashlib
import io
import json
import tarfile
from pathlib import Path

from testos_cli.local_retest import write

PIN = "GbO9ugb0YTZatPd/hqCGR0FSwbr82H6OzG04yzdrG7XOe4QZ0jhQ+kOsB29zqkzoYJLmLxbbrFiuwbQu891XnQ=="
SOURCES = [
    "bin/jsonexport.js",
    "lib/index.js",
    "lib/core/eol.js",
    "lib/core/escape-delimiters.js",
    "lib/core/helper.js",
    "lib/core/join-rows.js",
    "lib/core/stream.js",
    "lib/parser/csv.js",
    "lib/parser/handler.js",
]


def prepare(archive: Path, root: Path, image: str, wsl: str | None):
    blob = archive.read_bytes()
    if base64.b64encode(hashlib.sha512(blob).digest()).decode() != PIN:
        raise ValueError("Expected jsonexport 3.2.0 from the npm registry")
    root.mkdir()
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as source:
        for name in [*SOURCES, "LICENSE"]:
            entry = source.getmember("package/" + name)
            if not entry.isfile() or entry.size > 65536:
                raise ValueError("Unexpected release content")
            target = root / "app" / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(source.extractfile(entry).read())
    (root / "run.sh").write_bytes(b'exec /usr/local/bin/node app/bin/jsonexport.js "$1" "$2"\n')
    for case, symbol, offset in [
        ("control", "x", 1),
        ("aligned", "界", 3),
        ("split", "界", 1),
        ("four", "🌱", 2),
        ("two", "é", 1),
        ("plain", "Z", 0),
    ]:
        # Place the chosen character relative to the 64 KiB file-read boundary.
        prefix = '[{"id":1,"text":"'
        text = "x" * (65536 - offset - len(prefix)) + symbol + "ok"
        rows = [dict(id=1, text=text), dict(id=2, text='A, "B"')]
        data = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
        assert data.startswith(prefix.encode()) and data[65536 - offset :].startswith(
            symbol.encode()
        )
        (root / (case + ".json")).write_bytes(data)
        with (root / (case + ".csv")).open("w", encoding="utf8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=["id", "text"], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        job = dict(script="run.sh", input=case + ".json", image=image, sources=SOURCES)
        if wsl:
            job.update(wsl=wsl)
        write(
            root / (case + "-plan.json"),
            dict(
                reference=case + ".csv",
                job=job,
                rules=dict(
                    kind="csv-export", columns=dict(id="integer", text="string"), unique=["id"]
                ),
            ),
        )
    write(
        root / "release.json",
        dict(
            package="jsonexport",
            version="3.2.0",
            sha512=PIN,
            sources=SOURCES,
            upstream="811a5d851e0c7a38eaf33ba859e16d9190ea8cad",
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("image")
    parser.add_argument("--wsl")
    args = parser.parse_args()
    prepare(args.archive, args.root, args.image, args.wsl)
