"""Common URL validation independent of platform-specific path rules."""

from urllib.parse import urlsplit, urlunsplit


def normalize_competition_url(value: str) -> str:
    """Normalize a user-entered site URL without assuming its platform or path."""
    raw = value.strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"https://{raw}"
    parsed = urlsplit(raw)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Competition URL must use HTTP or HTTPS.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Competition URL must have a host and must not contain credentials.")
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Competition URL contains an invalid port.") from exc
    return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path.rstrip("/"), "", ""))
