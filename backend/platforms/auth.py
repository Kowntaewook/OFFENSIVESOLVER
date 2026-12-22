"""Platform credential scoping helpers."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from backend.ctfd import normalize_ctfd_url
from backend.platforms.base import PlatformDetection
from backend.platforms.urls import normalize_competition_url

CTFD_AUTH_KEYS = ("ctfd_token", "ctfd_user", "ctfd_pass")


def ctfd_credential_scope(value: str) -> str:
    try:
        normalized = normalize_ctfd_url(normalize_competition_url(value))
        parsed = urlsplit(normalized)
        if not parsed.hostname:
            return ""
        scheme = parsed.scheme.lower()
        host = parsed.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        port = parsed.port
        default_port = 443 if scheme == "https" else 80
        suffix = f":{port}" if port and port != default_port else ""
        mount_path = parsed.path.rstrip("/")
        return f"{scheme}://{host}{suffix}{mount_path}"
    except (ValueError, TypeError):
        return ""


def platform_credential_scope(
    value: str,
    platform_id: str | None = None,
    adapter_scope: str = "",
) -> str:
    """Scope credentials to one adapter and its account/tenant boundary."""
    try:
        normalized = normalize_competition_url(value)
        parsed = urlsplit(normalized)
        if not parsed.hostname:
            return ""
        scheme = parsed.scheme.lower()
        host = parsed.hostname.lower()
        if ":" in host:
            host = f"[{host}]"
        port = parsed.port
        default_port = 443 if scheme == "https" else 80
        suffix = f":{port}" if port and port != default_port else ""
        hostname = parsed.hostname.lower().rstrip(".")
        identity = platform_id or (
            "dreamhack" if hostname in {"dreamhack.io", "www.dreamhack.io"} else "ctfd"
        )
        origin = f"{scheme}://{host}{suffix}"
        if adapter_scope.strip():
            adapter_scope = adapter_scope.strip()
            scoped_url = urlsplit(adapter_scope)
            boundary = adapter_scope if scoped_url.scheme in {"http", "https"} and scoped_url.hostname else f"{origin}|{adapter_scope}"
        elif identity == "dreamhack":
            boundary = "https://dreamhack.io"
        elif identity == "ctfd":
            ctfd_base = normalize_ctfd_url(normalized)
            boundary_url = urlsplit(ctfd_base)
            boundary = f"{scheme}://{host}{suffix}{boundary_url.path.rstrip('/')}"
        else:
            # Third-party adapters default to one account boundary per origin.
            # They can return credential_scope to distinguish tenants on that host.
            boundary = origin
        return f"{identity}|{boundary}"
    except (ValueError, TypeError):
        return ""


def platform_auth_for_url(
    previous: dict[str, Any],
    candidate: dict[str, Any],
    submitted: dict[str, Any],
    *,
    target_scope: str = "",
) -> dict[str, Any]:
    """Keep saved platform credentials bound to one detected account boundary."""
    target_scope = target_scope or platform_credential_scope(
        str(candidate.get("ctfd_url", "")),
        str(candidate.get("platform_id") or "") or None,
    )
    previous_scope = str(previous.get("platform_credential_scope") or "")
    if not previous_scope:
        legacy_scope = str(previous.get("ctfd_credential_scope") or "")
        previous_scope = f"ctfd|{legacy_scope}" if legacy_scope else platform_credential_scope(
            str(previous.get("ctfd_url", "")),
            str(previous.get("platform_id") or "") or None,
        )
    candidate_fields = candidate.get("platform_auth")
    submitted_fields = submitted.get("platform_auth")
    candidate_fields = candidate_fields if isinstance(candidate_fields, dict) else {}
    submitted_fields = submitted_fields if isinstance(submitted_fields, dict) else {}
    auth = {key: str(candidate.get(key) or "") for key in CTFD_AUTH_KEYS}
    platform_fields = {
        str(key): str(value)
        for key, value in candidate_fields.items()
        if isinstance(key, str) and isinstance(value, str) and value
    }
    if previous_scope != target_scope or not target_scope:
        active_keys = ("ctfd_token",) if candidate.get("ctfd_auth_mode", "token") == "token" else ("ctfd_user", "ctfd_pass")
        explicitly_entered = any(str(submitted.get(key) or "").strip() for key in active_keys)
        auth = {key: "" for key in CTFD_AUTH_KEYS}
        platform_fields = {}
        if explicitly_entered and target_scope:
            for key in active_keys:
                auth[key] = str(submitted.get(key) or "")
        if target_scope:
            platform_fields = {
                str(key): value
                for key, value in submitted_fields.items()
                if isinstance(key, str) and isinstance(value, str) and value
            }
    elif submitted_fields:
        platform_fields.update(
            {
                str(key): value
                for key, value in submitted_fields.items()
                if isinstance(key, str) and isinstance(value, str) and value
            }
        )
    has_auth = any(auth[key] for key in CTFD_AUTH_KEYS)
    has_platform_auth = any(platform_fields.values())
    auth["platform_auth"] = platform_fields
    auth["platform_auth_scope"] = target_scope if has_platform_auth else ""
    auth["platform_credential_scope"] = target_scope if has_auth else ""
    if has_platform_auth:
        auth["platform_credential_scope"] = target_scope
    auth["ctfd_credential_scope"] = (
        ctfd_credential_scope(str(candidate.get("ctfd_url", "")))
        if has_auth and target_scope.startswith("ctfd|") else ""
    )
    auth["ctfd_credential_origin"] = ""  # Clear the earlier origin-only scope key.
    return auth


def select_platform_auth(
    detection: PlatformDetection,
    auth_mode: str,
    credentials: dict[str, Any],
) -> dict[str, str]:
    """Pass only the fields declared for the positively detected auth mode."""
    fields = (detection.auth_fields or {}).get(auth_mode, [])
    if fields:
        keys = {str(field.get("key", "")) for field in fields if field.get("key")}
    elif auth_mode == "token":
        keys = {"token"}
    elif auth_mode == "login":
        keys = {"username", "password"}
    elif auth_mode == "none":
        keys = set()
    else:
        # Adapter modes without a declared schema are intentionally not given
        # arbitrary credentials; they need an explicit field contract first.
        keys = set()
    return {
        key: str(value)
        for key, value in credentials.items()
        if key in keys and isinstance(value, str) and value
    }


# Backward-compatible alias for callers written before generic platform auth.
ctfd_auth_for_url = platform_auth_for_url
