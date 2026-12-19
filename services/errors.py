"""Service-layer errors. MCP tools (Phase 3) will map these to structured
{"success": False, "error": ...} responses, so messages must stay user-safe.
"""


class HRServiceError(Exception):
    """Base class for expected, user-facing service failures."""


class NotFoundError(HRServiceError):
    """The requested record does not exist."""


class PermissionDeniedError(HRServiceError):
    """The authenticated actor is not authorized for this operation."""


class ValidationError(HRServiceError):
    """Input failed validation (bad dates, insufficient balance, ...)."""
