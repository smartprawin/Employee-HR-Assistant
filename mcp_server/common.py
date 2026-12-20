"""Shared helpers for MCP tool wrappers (Phase 3).

Tools always return a structured envelope:
- success: {"success": True, ...service result...}
- failure: {"success": False, "error": <msg>, "error_type": <class name>}
mapping the service-layer errors defined in services/errors.py. Unexpected
exceptions are deliberately not swallowed so real bugs surface as MCP
tool errors instead of being disguised as user errors.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from database.models import Actor
from services.errors import HRServiceError, ValidationError

ActorProvider = Actor | Callable[[], Actor]


def resolve_actor(provider: ActorProvider) -> Actor:
    return provider() if callable(provider) else provider


def ok(result: dict) -> dict:
    return {"success": True, **result}


def ok_list(results: list, key: str = "results") -> dict:
    return {"success": True, "count": len(results), key: results}


def error_envelope(exc: Exception) -> dict:
    return {
        "success": False,
        "error": str(exc),
        "error_type": type(exc).__name__,
    }


def run(fn) -> dict[str, Any]:
    """Execute a service call, mapping expected service errors to envelopes."""
    try:
        return fn()
    except HRServiceError as exc:
        return error_envelope(exc)


def require_nonempty(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValidationError(f"{field} must not be empty.")
    return value


def require_positive_id(value: int, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValidationError(f"{field} must be a positive integer.")
    return value
