import ipaddress
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import unquote, urlsplit

from testos_contracts import TargetAuthorization

_BLOCKED_IPS = {
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("100.100.100.200"),
    ipaddress.ip_address("fd00:ec2::254"),
}
_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def normalize_host(host: str) -> str:
    """Normalize an authorization host without silently widening its scope."""
    value = host.strip().rstrip(".").lower()
    if not value or any(character in value for character in "/\\@?#"):
        raise ValueError("invalid authorization host")
    try:
        return ipaddress.ip_address(value).compressed
    except ValueError:
        pass
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise ValueError("invalid internationalized hostname") from exc
    if len(value) > 253 or any(not _HOST_LABEL.fullmatch(x) for x in value.split(".")):
        raise ValueError("invalid hostname")
    return value


def _matches_path_prefix(path: str, prefix: str) -> bool:
    if prefix in {"", "/"}:
        return True
    normalized = prefix.rstrip("/")
    return path == normalized or path.startswith(f"{normalized}/")


def _validate_literal_path(path: str) -> str | None:
    decoded = unquote(path)
    if "\\" in decoded or "\x00" in decoded or re.search(r"%2f|%5c", path, re.IGNORECASE):
        return "unsafe path encoding"
    segments = decoded.split("/")
    if any(segment == ".." for segment in segments):
        return "parent path traversal not allowed"
    if re.search(r"(?:^|/)\.(?:/|$)", decoded):
        return "dot path segment not allowed"
    return None


@dataclass(frozen=True)
class EgressPolicy:
    allowed_hosts: set[str]
    allowed_ports: set[int]
    allowed_schemes: set[str] = field(default_factory=lambda: {"http", "https"})
    allowed_path_prefixes: set[str] = field(default_factory=lambda: {""})
    allow_private_networks: bool = False
    allow_loopback: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "allowed_hosts", {normalize_host(x) for x in self.allowed_hosts})
        if any(port < 1 or port > 65535 for port in self.allowed_ports):
            raise ValueError("egress ports must be between 1 and 65535")
        if not self.allowed_schemes <= {"http", "https"}:
            raise ValueError("only http and https egress are supported")

    def validate_url(self, url: str) -> str | None:
        if any(ord(character) < 32 for character in url) or "\\" in url:
            return "unsafe URL characters"
        try:
            parsed = urlsplit(url)
            host = normalize_host(parsed.hostname or "")
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except (ValueError, UnicodeError):
            return "malformed URL"
        if parsed.scheme not in self.allowed_schemes:
            return f"scheme not allowed: {parsed.scheme}"
        if parsed.username is not None or parsed.password is not None:
            return "URL credentials not allowed"
        if parsed.fragment:
            return "URL fragments not allowed"
        if host not in self.allowed_hosts:
            return f"host not allowed: {host}"
        if port not in self.allowed_ports:
            return f"port not allowed: {port}"
        path_reason = _validate_literal_path(parsed.path)
        if path_reason:
            return path_reason
        if not any(
            _matches_path_prefix(parsed.path, prefix)
            for prefix in self.allowed_path_prefixes
        ):
            return f"path not allowed: {parsed.path}"

        if host == "localhost" or host.endswith(".localhost"):
            return None if self.allow_loopback else "loopback hostname not allowed"
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return None
        if address in _BLOCKED_IPS:
            return f"blocked metadata address: {address}"
        if address.is_loopback:
            return None if self.allow_loopback else "loopback address not allowed"
        if (address.is_private or not address.is_global) and not self.allow_private_networks:
            return f"private network not allowed: {address}"
        if address.is_unspecified or address.is_link_local or address.is_multicast:
            return f"blocked address class: {address}"
        return None

    def validate_resolved_addresses(self, addresses: Iterable[str]) -> list[str]:
        """Recheck every DNS answer; callers must use this at connection time."""
        reasons: list[str] = []
        resolved = list(addresses)
        if not resolved:
            return ["hostname resolved to no addresses"]
        for value in resolved:
            try:
                address = ipaddress.ip_address(value)
            except ValueError:
                reasons.append(f"invalid resolved address: {value}")
                continue
            if address in _BLOCKED_IPS:
                reasons.append(f"blocked metadata address: {address}")
            elif address.is_loopback:
                if not self.allow_loopback:
                    reasons.append(f"blocked resolved loopback address: {address}")
            elif address.is_unspecified or address.is_link_local or address.is_multicast:
                reasons.append(f"blocked resolved address class: {address}")
            elif (address.is_private or not address.is_global) and not self.allow_private_networks:
                reasons.append(f"blocked resolved private address: {address}")
        return reasons

    def validate_redirect(
        self,
        current_url: str,
        next_url: str,
        *,
        max_redirects: int = 1,
    ) -> str | None:
        if max_redirects < 1:
            return "redirect limit exceeded"
        current_reason = self.validate_url(current_url)
        if current_reason:
            return current_reason
        next_reason = self.validate_url(next_url)
        if next_reason:
            return next_reason
        current = urlsplit(current_url)
        following = urlsplit(next_url)
        if current.scheme == "https" and following.scheme != "https":
            return "HTTPS downgrade redirect not allowed"
        return None


def validate_target_authorization(
    authorization: TargetAuthorization,
    *,
    target: str,
    url: str,
    requested_rate: float,
    requested_concurrency: int,
    requested_duration_seconds: float,
    now: datetime,
) -> list[str]:
    reasons: list[str] = []
    if any(value < 0 for value in (requested_rate, requested_duration_seconds)):
        reasons.append("requested load values must be non-negative")
    if requested_concurrency < 0:
        reasons.append("requested concurrency must be non-negative")
    if authorization.target != target:
        reasons.append("authorization target does not match scenario target")
    if authorization.is_expired(now) or authorization.verified_at > now:
        reasons.append("target authorization is not valid at the current time")
    try:
        host = normalize_host(authorization.host)
    except ValueError:
        return [*reasons, "invalid target authorization host"]
    try:
        parsed = urlsplit(url)
        url_host = normalize_host(parsed.hostname or "")
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except (ValueError, UnicodeError):
        return [*reasons, "malformed target URL"]
    if url_host != host:
        reasons.append("target host is outside authorization scope")
    if port not in authorization.ports:
        reasons.append("target port is outside authorization scope")
    if parsed.scheme not in authorization.schemes:
        reasons.append("target scheme is outside authorization scope")
    path_reason = _validate_literal_path(parsed.path)
    if path_reason:
        reasons.append(path_reason)
    elif not any(
        _matches_path_prefix(parsed.path, prefix) for prefix in authorization.path_prefixes
    ):
        reasons.append("target path is outside authorization scope")
    if requested_rate > authorization.max_rate:
        reasons.append("requested rate exceeds authorization limit")
    if requested_concurrency > authorization.max_concurrency:
        reasons.append("requested concurrency exceeds authorization limit")
    if requested_duration_seconds > authorization.max_duration_seconds:
        reasons.append("requested duration exceeds authorization limit")
    return reasons
