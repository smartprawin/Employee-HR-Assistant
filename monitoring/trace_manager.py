"""In-memory execution trace manager (Phase 8).

Keeps a bounded ring of operational trace records (query, tool, status,
duration, redacted detail) for the current process — the live counterpart
of the persistent ExecutionLogger. No chain-of-thought is ever stored.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from monitoring.redaction import redact_mapping


class TraceManager:
    def __init__(self, max_records: int = 500):
        self._records: deque[dict] = deque(maxlen=max_records)
        self._lock = threading.Lock()

    def record(self, actor_id: str, action: str, *, query=None, tool=None,
               success: bool = True, status: str = "completed",
               duration_ms: float = 0, detail=None) -> dict:
        trace = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "actor": actor_id,
            "action": action,
            "query": query,
            "tool": tool,
            "status": status,
            "success": success,
            "duration_ms": round(duration_ms),
            "detail": redact_mapping(detail) if detail is not None else None,
        }
        with self._lock:
            self._records.append(trace)
        return trace

    @contextmanager
    def timed(self, actor_id: str, action: str, **kwargs) -> Iterator[dict]:
        """Record a trace on exit, measuring duration automatically."""
        start = time.monotonic()
        holder: dict = {}
        try:
            yield holder
        finally:
            self.record(
                actor_id, action,
                duration_ms=(time.monotonic() - start) * 1000,
                **{**kwargs, **holder},
            )

    def recent(self, limit: int = 50) -> list[dict]:
        with self._lock:
            records = list(self._records)
        return records[-limit:] if limit else records

    def filter(self, *, tool=None, success=None, actor=None) -> list[dict]:
        out = []
        for rec in self.recent(limit=0):
            if tool is not None and rec.get("tool") != tool:
                continue
            if success is not None and rec.get("success") != success:
                continue
            if actor is not None and rec.get("actor") != actor:
                continue
            out.append(rec)
        return out

    def stats(self) -> dict:
        with self._lock:
            records = list(self._records)
        total = len(records)
        succeeded = sum(1 for r in records if r.get("success"))
        by_tool: dict[str, int] = {}
        for r in records:
            if r.get("tool"):
                by_tool[r["tool"]] = by_tool.get(r["tool"], 0) + 1
        durations = [r["duration_ms"] for r in records]
        return {
            "total": total,
            "succeeded": succeeded,
            "failed": total - succeeded,
            "by_tool": dict(sorted(by_tool.items())),
            "avg_duration_ms": round(sum(durations) / len(durations), 1) if durations else 0,
        }

    def clear(self) -> None:
        with self._lock:
            self._records.clear()

    def __len__(self) -> int:
        return len(self._records)
