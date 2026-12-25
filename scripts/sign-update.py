"""Offline release signer. Read the DPAPI-unwrapped seed only from a private pipe."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main() -> None:
    key = Ed25519PrivateKey.from_private_bytes(
        base64.b64decode(sys.stdin.readline().strip(), validate=True)
    )
    public = key.public_key().public_bytes_raw().hex()
    if sys.argv[1:] == ["--public"]:
        print(public)
        return

    from testos_cli.desktop_update import PUBLIC, VERSION, canonical, filename, verify

    if public != PUBLIC:
        raise ValueError("Signing identity differs from installed trust anchor")
    folder, notes = map(Path, sys.argv[1:])
    installer = folder / filename(VERSION)
    with installer.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    payload = dict(
        channel="alpha",
        version=VERSION,
        notes=notes.read_text("utf-8").strip(),
        size=installer.stat().st_size,
        sha256=digest,
        platform="windows-x64",
        schema=1,
    )
    envelope = dict(payload=payload, signature=key.sign(canonical(payload)).hex())
    verify(envelope)
    with (folder / "alpha.json").open("x", encoding="utf-8") as out:
        json.dump(envelope, out, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
