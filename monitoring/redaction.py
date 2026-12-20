"""Sensitive-value redaction for logs/traces (Phase 8).

Single implementation shared by the execution logger, trace manager, and
the Streamlit monitoring screen (docs Section 14: sensitive tool
inputs/outputs are redacted in monitoring/logs).
"""

from __future__ import annotations

_SENSITIVE_KEYS = ("token", "password", "secret", "authorization")


def redact_mapping(data) -> object:
    """Recursively redact sensitive values in dicts/lists for display/logging."""
    if isinstance(data, dict):
        out = {}
        for key, value in data.items():
            lowered = str(key).lower()
            if any(s in lowered for s in _SENSITIVE_KEYS):
                out[key] = "***redacted***"
            elif lowered == "email" and isinstance(value, str) and "@" in value:
                local, _, domain = value.partition("@")
                out[key] = f"{local[:1]}***@{domain}"
            else:
                out[key] = redact_mapping(value)
        return out
    if isinstance(data, list):
        return [redact_mapping(v) for v in data]
    return data
