import re

_REDACTION_PATTERNS = [
    re.compile(r"(?i)(\"?authorization\"?\s*[:=]\s*)(bearer\s+)?(\"[^\"]*\"|[^\s,}]+)"),
    re.compile(r"(?i)(\"?set-cookie\"?\s*[:=]\s*)(\"[^\"]*\"|[^\n]+)"),
    re.compile(r"(?i)(\"?cookie\"?\s*[:=]\s*)(\"[^\"]*\"|[^\n]+)"),
    re.compile(
        r"(?i)(\"?(?:password|token|secret|api_key)\"?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,}]+)"
    ),
]


def redact_text(text: str) -> str:
    redacted = text
    for pattern in _REDACTION_PATTERNS:
        redacted = pattern.sub(lambda match: f"{match.group(1)}<redacted>", redacted)
    return redacted
