import pytest

from testos_evidence import FileSystemEvidenceStore, redact_text


def test_redacts_authorization_header() -> None:
    text = 'Authorization: Bearer abc123\nCookie: session=secret\n'
    redacted = redact_text(text)
    assert "abc123" not in redacted
    assert "session=secret" not in redacted


def test_redacts_json_credentials() -> None:
    text = '{"Authorization": "Bearer abc123", "Cookie": "session=secret"}'
    redacted = redact_text(text)
    assert "abc123" not in redacted
    assert "session=secret" not in redacted


def test_store_writes_hashed_artifact(tmp_path) -> None:
    store = FileSystemEvidenceStore(tmp_path)
    artifact = store.write_text("run-1", "log.txt", "hello", kind="log", redact=False)
    assert artifact.size == 5
    assert store.verify(artifact)
    assert store.read_bytes(artifact) == b"hello"


@pytest.mark.parametrize("run_id", [".", "..", ""])
def test_store_rejects_unsafe_run_id(tmp_path, run_id: str) -> None:
    store = FileSystemEvidenceStore(tmp_path)

    with pytest.raises(ValueError, match="unsafe evidence run id"):
        store.write_text(run_id, "log.txt", "hello", redact=False)
