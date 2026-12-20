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
    # Phase 3 standalone-server actor (local dev only). The authenticated
    # session replaces this in Phase 7; it is never supplied by the LLM.
    # Defaults to the seeded HR admin (EMP104) so tools work out of the box.
    hr_actor_id: str = "EMP104"
    hr_actor_role: str = "hr_admin"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=_resolve(os.getenv("DATABASE_PATH", "data/hr.db")),
            policies_dir=_resolve(os.getenv("POLICIES_DIR", "policies")),
            hr_actor_id=os.getenv("HR_ACTOR_ID", "EMP104"),
            hr_actor_role=os.getenv("HR_ACTOR_ROLE", "hr_admin"),
        )

    def actor(self):  # -> database.models.Actor (deferred import avoids cycles)
        from database.models import Actor

        return Actor(self.hr_actor_id, self.hr_actor_role)


def get_settings() -> Settings:
    return Settings.from_env()
