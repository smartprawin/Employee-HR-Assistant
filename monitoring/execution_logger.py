"""Persistent structured execution logger (Phase 8).

Appends one JSON object per line (JSONL) to a log file: timestamp, actor,
action/query, tool + redacted arguments/result summary, status, error
type, duration. This is the durable counterpart of the UI's in-memory
traces and of TraceManager. Logging failures never break the app: writes
are best-effort and return False instead of raising.

Default path: logs/executions.jsonl under the project root (gitignored).
Override with EXECUTION_LOG_PATH env or by passing a path explicitly.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from config.settings import ROOT_DIR
from monitoring.redaction import redact_mapping


def default_log_path() -> Path:
    env = os.getenv("EXECUTION_LOG_PATH")
    if env:
        path = Path(env)
        return path if path.is_absolute() else ROOT_DIR / path
    return ROOT_DIR / "logs" / "executions.jsonl"


class ExecutionLogger:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else default_log_path()
        self._lock = threading.Lock()

    def log(self, record: dict) -> bool:
        """Append one redacted record. Returns False (never raises) on failure."""
        entry = {
            "timestamp": record.get("timestamp") or datetime.now().isoformat(timespec="seconds"),
            "actor": record.get("actor"),
            "action": record.get("action"),
            "query": record.get("query"),
            "tool": record.get("tool"),
            "status": record.get("status", "completed"),
            "success": bool(record.get("success", True)),
            "duration_ms": record.get("duration_ms", 0),
            "detail": redact_mapping(record.get("detail")) if record.get("detail") is not None else None,
        }
        try:
            line = json.dumps(entry, default=str)
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            return True
        except OSError:
            return False

    def read_all(self) -> list[dict]:
        """All logged records (oldest first); [] if the file doesn't exist."""
        if not self.path.is_file():
            return []
        records: list[dict] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue  # tolerate a torn last line from a killed process
            if isinstance(parsed, dict):
                records.append(parsed)
        return records

    def recent(self, limit: int = 50) -> list[dict]:
        records = self.read_all()
        return records[-limit:] if limit else records

    def __len__(self) -> int:
        return len(self.read_all())
