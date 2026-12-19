"""Environment-based configuration (Phase 2).

Values come from environment variables (see .env.example). Relative paths
are resolved against the project root, not the process working directory,
so the app behaves the same regardless of where it is launched from.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

LEAVE_TYPES = ("Casual Leave", "Sick Leave", "Earned Leave", "Maternity Leave")


def _resolve(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT_DIR / path


@dataclass(frozen=True)
class Settings:
    database_path: Path
    policies_dir: Path

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=_resolve(os.getenv("DATABASE_PATH", "data/hr.db")),
            policies_dir=_resolve(os.getenv("POLICIES_DIR", "policies")),
        )


def get_settings() -> Settings:
    return Settings.from_env()
