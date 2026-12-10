import hashlib
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from testos_contracts import EngineProbe


@lru_cache(maxsize=32)
def _fingerprint(path: str, size: int, modified_ns: int) -> str:
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def probe_executable(binary: str, arguments: list[str]) -> EngineProbe:
    resolved = shutil.which(binary)
    if resolved is None:
        return EngineProbe(available=False, reason=f"engine executable not found: {binary}")
    try:
        process = subprocess.run(
            [resolved, *arguments], capture_output=True, text=True, timeout=10, check=True
        )
        version = (process.stdout or process.stderr).strip().splitlines()[0]
        info = Path(resolved).stat()
        return EngineProbe(
            available=True,
            version=version,
            executable=str(Path(resolved).resolve()),
            fingerprint=_fingerprint(resolved, info.st_size, info.st_mtime_ns),
        )
    except (OSError, subprocess.SubprocessError, IndexError) as exc:
        return EngineProbe(available=False, reason=f"engine check failed: {type(exc).__name__}")
