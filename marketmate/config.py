"""Runtime configuration, read once from the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_FILES = frozenset({"index.html", "app.js", "styles.css"})


def _default_db_path() -> Path:
    # Serverless filesystems are read-only except /tmp (data there is ephemeral).
    if os.environ.get("VERCEL"):
        return Path("/tmp/marketmate.sqlite3")
    return ROOT / "marketmate.sqlite3"


@dataclass(frozen=True)
class Config:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("MARKETMATE_DB", _default_db_path())))
    gemini_key: str = field(default_factory=lambda: os.environ.get("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"))
    supabase_url: str = field(default_factory=lambda: os.environ.get("SUPABASE_URL", "").rstrip("/"))
    supabase_anon_key: str = field(default_factory=lambda: os.environ.get("SUPABASE_PUBLISHABLE_KEY", os.environ.get("SUPABASE_ANON_KEY", "")))
    host: str = field(default_factory=lambda: os.environ.get("MARKETMATE_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("PORT", "8000")))
    rate_limit: int = field(default_factory=lambda: int(os.environ.get("MARKETMATE_RATE_LIMIT", "120")))
    ai_rate_limit: int = field(default_factory=lambda: int(os.environ.get("MARKETMATE_AI_RATE_LIMIT", "20")))
    max_body_bytes: int = 64 * 1024
    behind_proxy: bool = field(default_factory=lambda: bool(os.environ.get("VERCEL")))
    vercel: bool = field(default_factory=lambda: bool(os.environ.get("VERCEL")))

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_key)

    @property
    def supabase_enabled(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)
