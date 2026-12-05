import re

_SECRET_PATTERNS = (
    # AWS access key IDs have a fixed 20-character shape (including the prefix).
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"AIza[0-9A-Za-z_-]{25,}"),
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"),
)

_LABELED_SECRET = re.compile(
    r"(?i)\b(?:api[_-]?key|client[_-]?secret|password|access[_-]?token|token)"
    r"\s*[:=]\s*['\"]?(?P<value>[^\s,;\"'<>]{8,})"
)
_PLACEHOLDER_VALUES = {
    "example", "placeholder", "redacted", "changeme", "change-me", "dummy", "test",
    "not-a-real-key", "not-a-secret",
}
_PLACEHOLDER_PREFIX = re.compile(r"^(?:your|example|placeholder|redacted|dummy|test)[_-][a-z0-9_-]*$")


def contains_credential(text: str) -> bool:
    if any(pattern.search(text) for pattern in _SECRET_PATTERNS):
        return True

    for match in _LABELED_SECRET.finditer(text):
        value = match.group("value").strip().lower()
        # Common documentation placeholders should remain usable in explanations.
        if value not in _PLACEHOLDER_VALUES and not _PLACEHOLDER_PREFIX.fullmatch(value):
            return True
    return False


def redact_if_credential_detected(text: str) -> str:
    """Fail closed for exported text: never persist text matching known secret patterns."""
    if contains_credential(text):
        return "[REDACTED: credential-like content detected]"
    return text
