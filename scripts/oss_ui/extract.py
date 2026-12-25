"""Extract only Excalidraw's public static site, never execute an image or its setup scripts."""

import hashlib
import io
import re
import sys
import tarfile
from pathlib import Path

import httpx

IMAGE = "excalidraw/excalidraw"
PIN = "sha256:4542f30bea392b833822d0e7db4fa2220e6706ca962c082add2665159fa91758"
PREFIX = "usr/share/nginx/html/"


def download(dest: Path) -> None:
    dest.mkdir()
    with httpx.Client(timeout=60) as c:
        token = (
            c.get(
                "https://auth.docker.io/token",
                params={"service": "registry.docker.io", "scope": f"repository:{IMAGE}:pull"},
            )
            .raise_for_status()
            .json()["token"]
        )

        def get(kind: str, digest: str) -> bytes:
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise ValueError("Invalid identifier")
            res = c.get(
                f"https://registry-1.docker.io/v2/{IMAGE}/{kind}/{digest}",
                headers={
                    "Authorization": "Bearer " + token,
                    "Accept": "application/vnd.oci.image.manifest.v1+json"
                    if kind == "manifests"
                    else "*/*",
                },
            )
            if res.is_redirect:
                url = res.headers["location"]
                if not url.startswith("https://"):
                    raise ValueError("HTTPS required")
                res = c.get(url)
            if (
                res.status_code != 200
                or "sha256:" + hashlib.sha256(res.content).hexdigest() != digest
            ):
                raise ValueError(f"Unverified {kind}, HTTP {res.status_code}")
            return res.content

        import json

        manifest = json.loads(get("manifests", PIN))
        total = 0
        for layer in manifest["layers"]:
            print(layer["size"], flush=True)
            blob = get("blobs", layer["digest"])
            with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as archive:
                for item in archive:
                    if not item.name.startswith(PREFIX) or not item.isfile():
                        continue
                    name = item.name[len(PREFIX) :]
                    if (
                        not name
                        or "\\" in name
                        or ":" in name
                        or ".." in name.split("/")
                        or any(x.startswith(".wh.") for x in name.split("/"))
                    ):
                        raise ValueError("Unexpected image entry")
                    total += item.size
                    path = (dest / name).resolve()
                    if total > 300_000_000 or not path.is_relative_to(dest.resolve()):
                        raise ValueError("Unexpected file or size")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(archive.extractfile(item).read())
        assert (dest / "index.html").is_file() and any(dest.rglob("*.js"))
        print("Static files ready", total)


if __name__ == "__main__":
    try:
        download(Path(sys.argv[1]))
    except httpx.HTTPError as exc:
        raise SystemExit(type(exc).__name__) from None
