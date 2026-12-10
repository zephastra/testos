import hashlib
from pathlib import Path

from testos_contracts import Artifact

from .redaction import redact_text


class FileSystemEvidenceStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _safe_component(value: str, label: str) -> str:
        if value in {"", ".", ".."}:
            raise ValueError(f"unsafe evidence {label}: {value!r}")
        return value.replace("/", "_").replace("\\", "_")

    def _path(self, run_id: str, name: str) -> Path:
        safe_run_id = self._safe_component(run_id, "run id")
        safe_name = self._safe_component(name, "name")
        run_dir = self.root / safe_run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir / safe_name

    @staticmethod
    def _hash(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def write_text(
        self,
        run_id: str,
        name: str,
        text: str,
        *,
        kind: str = "log",
        redact: bool = True,
        retention_class: str = "default",
    ) -> Artifact:
        payload = redact_text(text) if redact else text
        return self.write_bytes(
            run_id,
            name,
            payload.encode("utf-8"),
            kind=kind,
            redaction_applied=redact,
            retention_class=retention_class,
        )

    def write_bytes(
        self,
        run_id: str,
        name: str,
        data: bytes,
        *,
        kind: str = "binary",
        redaction_applied: bool = False,
        retention_class: str = "default",
    ) -> Artifact:
        path = self._path(run_id, name)
        path.write_bytes(data)
        return Artifact(
            run_id=run_id,
            kind=kind,
            path=str(path),
            sha256=self._hash(data),
            size=len(data),
            redaction_applied=redaction_applied,
            retention_class=retention_class,
        )

    def read_bytes(self, artifact: Artifact) -> bytes:
        return Path(artifact.path).read_bytes()

    def verify(self, artifact: Artifact) -> bool:
        return self._hash(self.read_bytes(artifact)) == artifact.sha256
