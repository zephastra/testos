from datetime import datetime, timedelta, timezone

from testos_contracts import TargetAuthorization
from testos_policy import EgressPolicy, normalize_host, validate_target_authorization


def test_metadata_address_is_blocked() -> None:
    policy = EgressPolicy({"169.254.169.254"}, {80})
    assert policy.validate_url("http://169.254.169.254/latest") is not None


def test_unlisted_host_is_blocked() -> None:
    policy = EgressPolicy({"example.com"}, {80})
    assert policy.validate_url("http://other.example.com/") is not None


def test_allowed_host_passes() -> None:
    policy = EgressPolicy({"example.com"}, {80}, allowed_path_prefixes={"/api"})
    assert policy.validate_url("http://example.com/api") is None
    assert policy.validate_url("http://example.com/api/work") is None


def test_path_prefix_does_not_allow_sibling_paths() -> None:
    policy = EgressPolicy({"example.com"}, {80}, allowed_path_prefixes={"/api"})
    assert policy.validate_url("http://example.com/api-evil") is not None


def test_private_network_is_blocked_by_default() -> None:
    policy = EgressPolicy({"10.0.0.1"}, {80})
    assert policy.validate_url("http://10.0.0.1/api") is not None


def test_authorization_rejects_rate_above_limit() -> None:
    now = datetime.now(timezone.utc)
    authorization = TargetAuthorization(
        id="auth-1",
        target="target-1",
        host="example.com",
        ports=[80],
        schemes=["http"],
        path_prefixes=["/api"],
        max_rate=10,
        max_concurrency=100,
        max_duration_seconds=60,
        proof_type="test",
        verified_at=now,
        expires_at=now + timedelta(minutes=5),
    )

    reasons = validate_target_authorization(
        authorization,
        target="target-1",
        url="http://example.com/api/work",
        requested_rate=11,
        requested_concurrency=11,
        requested_duration_seconds=10,
        now=now,
    )

    assert reasons == ["requested rate exceeds authorization limit"]


def test_hostname_normalization_is_exact() -> None:
    assert normalize_host(" EXAMPLE.COM. ") == "example.com"
    assert normalize_host("127.0.0.1") == "127.0.0.1"


def test_credentials_and_control_characters_are_blocked() -> None:
    policy = EgressPolicy({"example.com"}, {80})
    assert policy.validate_url("http://user:pass@example.com/") is not None
    assert policy.validate_url("http://example.com/\r\nHost: internal") is not None
    assert policy.validate_url("http://example.com\\@127.0.0.1/") is not None


def test_encoded_path_traversal_is_blocked() -> None:
    policy = EgressPolicy({"example.com"}, {80})
    assert policy.validate_url("http://example.com/%2e%2e/admin") is not None
    assert policy.validate_url("http://example.com/a/%2Fadmin") is not None


def test_dns_resolution_rechecks_every_address() -> None:
    policy = EgressPolicy({"example.com"}, {443})
    assert policy.validate_resolved_addresses(["93.184.216.34", "127.0.0.1"])
    assert policy.validate_resolved_addresses(["169.254.169.254"])
    assert policy.validate_resolved_addresses([])
    assert policy.validate_resolved_addresses(["93.184.216.34"]) == []


def test_redirect_cannot_downgrade_or_escape_scope() -> None:
    policy = EgressPolicy({"example.com"}, {80, 443})
    assert policy.validate_redirect("https://example.com/a", "http://example.com/b") is not None
    assert policy.validate_redirect("https://example.com/a", "https://other.com/b") is not None
    assert policy.validate_redirect("https://example.com/a", "https://example.com/b") is None


def test_explicit_loopback_does_not_allow_other_private_addresses() -> None:
    policy = EgressPolicy({"127.0.0.1"}, {9001}, allow_loopback=True)
    assert policy.validate_resolved_addresses(["127.0.0.1", "::1"]) == []
    assert policy.validate_resolved_addresses(["10.0.0.5"])
    assert policy.validate_resolved_addresses(["169.254.169.254"])


def test_authorization_rejects_future_verification_time() -> None:
    now = datetime.now(timezone.utc)
    authorization = TargetAuthorization(
        id="auth-1",
        target="target-1",
        host="example.com",
        ports=[443],
        schemes=["https"],
        max_rate=10,
        max_concurrency=10,
        max_duration_seconds=60,
        proof_type="test",
        verified_at=now + timedelta(minutes=1),
        expires_at=now + timedelta(minutes=5),
    )
    reasons = validate_target_authorization(
        authorization,
        target="target-1",
        url="https://example.com/",
        requested_rate=1,
        requested_concurrency=1,
        requested_duration_seconds=10,
        now=now,
    )
    assert "target authorization is not valid at the current time" in reasons


def test_malformed_authorization_url_returns_reason() -> None:
    now = datetime.now(timezone.utc)
    authorization = TargetAuthorization(
        id="auth-1",
        target="target-1",
        host="example.com",
        ports=[443],
        schemes=["https"],
        max_rate=10,
        max_concurrency=10,
        max_duration_seconds=60,
        proof_type="test",
        verified_at=now,
        expires_at=now + timedelta(minutes=5),
    )
    reasons = validate_target_authorization(
        authorization,
        target="target-1",
        url="https://example.com:bad/",
        requested_rate=1,
        requested_concurrency=1,
        requested_duration_seconds=10,
        now=now,
    )
    assert "malformed target URL" in reasons
