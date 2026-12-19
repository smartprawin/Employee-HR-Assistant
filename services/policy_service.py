"""HR policy retrieval service (Phase 2).

Policies are markdown files in POLICIES_DIR, indexed by the hr_policies
table. Search is keyword scoring over title + category + body — deliberately
simple and deterministic. Only real document text is returned; when nothing
matches, search returns an empty list so callers can say so honestly
instead of fabricating policy content.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from database.models import Policy
from services.errors import NotFoundError

_STOPWORDS = {"the", "a", "an", "of", "for", "to", "in", "is", "what", "show", "me", "company"}


def _terms(query: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", query.lower()) if t not in _STOPWORDS]


class PolicyService:
    def __init__(self, conn: sqlite3.Connection, policies_dir: str | Path):
        self.conn = conn
        self.policies_dir = Path(policies_dir).resolve()

    def _policies(self) -> list[Policy]:
        rows = self.conn.execute("SELECT * FROM hr_policies ORDER BY policy_id").fetchall()
        return [Policy.from_row(r) for r in rows]

    def _read(self, policy: Policy) -> str:
        path = (self.policies_dir / policy.document_path).resolve()
        if self.policies_dir not in path.parents and path.parent != self.policies_dir:
            raise NotFoundError(f"Policy document escapes policies directory: {policy.policy_id}")
        if not path.is_file():
            raise NotFoundError(f"Policy document missing on disk: {policy.document_path}")
        return path.read_text(encoding="utf-8")

    def search_hr_policies(self, query: str, limit: int = 5) -> list[dict]:
        """Rank policies by keyword matches; never invent content."""
        terms = _terms(query)
        if not terms:
            return []
        scored: list[tuple[int, Policy, str]] = []
        for policy in self._policies():
            try:
                body = self._read(policy)
            except NotFoundError:
                continue
            haystack = f"{policy.title} {policy.category} {body}".lower()
            score = sum(haystack.count(term) for term in terms)
            # Title/category hits matter more than body mentions.
            score += 5 * sum(
                (policy.title + " " + policy.category).lower().count(term) for term in terms
            )
            if score:
                scored.append((score, policy, body))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [p.to_dict(match_score=s) for s, p, _ in scored[:limit]]

    def get_policy_details(self, policy_id: str) -> dict:
        row = self.conn.execute(
            "SELECT * FROM hr_policies WHERE policy_id = ?", (policy_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Policy not found: {policy_id}")
        policy = Policy.from_row(row)
        return policy.to_dict(content=self._read(policy))
