"""Human-in-the-loop approval manager (Phase 6).

Backend guarantees (docs Section 10):
- Approval belongs to the authenticated employee who requested the write:
  only that same Actor may approve/reject/execute it. The LLM never calls
  this API — the agent only *creates* pending approvals; approve/reject are
  invoked by the human-facing layer (Streamlit buttons in Phase 7).
- Payload-bound: each token is bound to a SHA-256 hash of the exact
  {tool, arguments, requester} payload; any mutation invalidates it.
- Single-use: PENDING -> APPROVED -> EXECUTED, or -> REJECTED/EXPIRED.
  Terminal states cannot transition further; execution consumes the token.
- Expiring: pending approvals live for `ttl_seconds` (default 300s).

State is process-local (in-memory). That matches the single-process local
app for now; persisting approvals (e.g. in SQLite) is a Phase 8 hardening
option — the public API here would not change.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from enum import Enum

from database.models import Actor

PENDING = "PENDING"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
EXECUTED = "EXECUTED"
EXPIRED = "EXPIRED"


class ApprovalError(Exception):
    """Base class for expected approval failures."""


class ApprovalNotFoundError(ApprovalError):
    """No approval exists for the given token."""


class ApprovalPermissionError(ApprovalError):
    """A different employee than the requester tried to act on the approval."""


class ApprovalExpiredError(ApprovalError):
    """The pending approval outlived its TTL."""


class InvalidApprovalStateError(ApprovalError):
    """The approval is in a state that forbids the requested transition.

    Covers double-approval, use-after-reject, and double-execution
    (single-use enforcement).
    """


def payload_hash(tool_name: str, arguments: dict, requester_id: str) -> str:
    canonical = json.dumps(
        {"tool": tool_name, "arguments": arguments, "requester": requester_id},
        sort_keys=True, default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _human_summary(tool_name: str, arguments: dict) -> str:
    bits = ", ".join(f"{k}={v!r}" for k, v in arguments.items())
    return f"{tool_name}({bits})" if bits else f"{tool_name}()"


@dataclass
class ApprovalRequest:
    token: str
    tool_name: str
    arguments: dict
    requester_id: str
    requester_role: str
    payload_hash: str
    status: str = PENDING
    created_at: float = field(default_factory=time.monotonic)
    ttl_seconds: float = 300.0

    @property
    def expires_in_seconds(self) -> float:
        return self.ttl_seconds - (time.monotonic() - self.created_at)

    def preview(self) -> dict:
        """Human-reviewable preview shown before approval (Phase 7 UI)."""
        return {
            "token": self.token,
            "tool_name": self.tool_name,
            "arguments": dict(self.arguments),
            "requested_by": self.requester_id,
            "requested_by_role": self.requester_role,
            "status": self.status,
            "summary": _human_summary(self.tool_name, self.arguments),
            "expires_in_seconds": max(0.0, round(self.expires_in_seconds, 1)),
        }

    def to_dict(self) -> dict:
        return self.preview()


class ApprovalManager:
    """Creates and adjudicates single-use, payload-bound approval tokens."""

    def __init__(self, ttl_seconds: float = 300.0, clock=None):
        self.ttl_seconds = ttl_seconds
        self._clock = clock or time.monotonic
        self._approvals: dict[str, ApprovalRequest] = {}
        self._lock = threading.RLock()  # re-entrant: transitions call _load()

    # -- creation -----------------------------------------------------------

    def create_pending(
        self, actor: Actor, tool_name: str, arguments: dict
    ) -> ApprovalRequest:
        """Register a write awaiting human approval. Returns the request."""
        args = dict(arguments or {})
        req = ApprovalRequest(
            token=secrets.token_urlsafe(24),
            tool_name=tool_name,
            arguments=args,
            requester_id=actor.employee_id,
            requester_role=actor.role,
            payload_hash=payload_hash(tool_name, args, actor.employee_id),
            created_at=self._clock(),
            ttl_seconds=self.ttl_seconds,
        )
        with self._lock:
            self._approvals[req.token] = req
        return req

    # -- lookups / guards -----------------------------------------------------

    def get(self, token: str) -> ApprovalRequest:
        req = self._approvals.get(token or "")
        if req is None:
            raise ApprovalNotFoundError(f"Unknown approval token: {token!r}.")
        return req

    def _check_owner(self, req: ApprovalRequest, actor: Actor) -> None:
        if actor.employee_id != req.requester_id:
            raise ApprovalPermissionError(
                f"Approval {req.token[:8]}... belongs to {req.requester_id}; "
                f"{actor.employee_id} cannot approve/reject/execute it."
            )

    def _check_not_expired(self, req: ApprovalRequest) -> None:
        if req.status in (PENDING, APPROVED) and \
                (self._clock() - req.created_at) > req.ttl_seconds:
            req.status = EXPIRED
            raise ApprovalExpiredError(
                f"Approval for '{req.tool_name}' expired after {req.ttl_seconds:.0f}s. "
                "Please ask again."
            )

    def _check_payload_intact(self, req: ApprovalRequest) -> None:
        current = payload_hash(req.tool_name, req.arguments, req.requester_id)
        if current != req.payload_hash:
            raise InvalidApprovalStateError(
                "Approval payload has changed since creation; the approval is void. "
                "Please ask again."
            )

    def _load(self, token: str, actor: Actor) -> ApprovalRequest:
        with self._lock:
            req = self.get(token)
            self._check_owner(req, actor)
            self._check_not_expired(req)
            self._check_payload_intact(req)
            return req

    # -- transitions ------------------------------------------------------------

    def approve(self, token: str, actor: Actor) -> ApprovalRequest:
        """Human approval by the requester. PENDING -> APPROVED (once)."""
        with self._lock:
            req = self._load(token, actor)
            if req.status != PENDING:
                raise InvalidApprovalStateError(
                    f"Cannot approve an approval in state {req.status}."
                )
            req.status = APPROVED
            return req

    def reject(self, token: str, actor: Actor) -> ApprovalRequest:
        """Human rejection by the requester. PENDING -> REJECTED (terminal)."""
        with self._lock:
            req = self._load(token, actor)
            if req.status != PENDING:
                raise InvalidApprovalStateError(
                    f"Cannot reject an approval in state {req.status}."
                )
            req.status = REJECTED
            return req

    def consume_for_execution(self, token: str, actor: Actor) -> ApprovalRequest:
        """Claim the single execution right. APPROVED -> EXECUTED (once)."""
        with self._lock:
            req = self._load(token, actor)
            if req.status != APPROVED:
                raise InvalidApprovalStateError(
                    f"Cannot execute an approval in state {req.status}; "
                    "it must be APPROVED first (and can be executed only once)."
                )
            req.status = EXECUTED
            return req

    def pending_previews(self) -> list[dict]:
        with self._lock:
            out = []
            for req in self._approvals.values():
                if req.status == PENDING:
                    try:
                        self._check_not_expired(req)
                    except ApprovalExpiredError:
                        continue
                    out.append(req.preview())
            return out

    def __len__(self) -> int:
        return len(self._approvals)
