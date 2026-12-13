"""Backend settings, read from environment / .env (see .env.example)."""
from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field

from ..config import ROOT  # also loads .env

log = logging.getLogger("clinical_trainer.backend")


def _bool(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _db_url() -> str:
    """DATABASE_URL from .env; a relative SQLite path is taken from the project folder, not the current directory.

    On Vercel the project folder is read-only, so without DATABASE_URL a throwaway SQLite file in /tmp is used: it is
    wiped whenever the function restarts and is not shared between instances. Set DATABASE_URL to a PostgreSQL
    database there to keep accounts and progress."""
    url = os.getenv("DATABASE_URL")
    if not url and os.getenv("VERCEL"):
        log.warning("DATABASE_URL is not set: using a temporary SQLite file in /tmp (data will not persist).")
        return "sqlite:////tmp/app.db"
    url = url or "sqlite:///data/app.db"
    prefix = "sqlite:///"
    if url.startswith(prefix) and url != "sqlite:///:memory:":
        path = url[len(prefix):]
        if not (path.startswith("/") or (len(path) > 1 and path[1] == ":")):
            full = ROOT / path
            full.parent.mkdir(parents=True, exist_ok=True)
            url = prefix + full.as_posix()
    return url


def _api_prefix() -> str:
    """URL prefix every route is served under. Vercel forwards the original path (e.g. /api/auth/login)
    to the service, so on Vercel the default is /api; locally it is empty (http://localhost:8000/auth/login)."""
    raw = os.getenv("API_PREFIX")
    if raw is None:
        raw = "/api" if os.getenv("VERCEL") else ""
    raw = raw.strip().strip("/")
    return f"/{raw}" if raw else ""


@dataclass
class BackendSettings:
    env: str = field(default_factory=lambda: os.getenv("APP_ENV", "development"))  # development | production
    database_url: str = field(default_factory=_db_url)
    auto_migrate: bool = field(default_factory=lambda: _bool("DB_AUTO_MIGRATE", "1"))
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", ""))
    jwt_days: int = field(default_factory=lambda: int(os.getenv("JWT_DAYS", "7")))
    cookie_name: str = "access_token"
    cors_origins: list[str] = field(
        default_factory=lambda: [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
            if o.strip()
        ]
    )
    api_prefix: str = field(default_factory=_api_prefix)
    fake_llm: bool = field(default_factory=lambda: _bool("FAKE_LLM"))
    login_max_failures: int = field(default_factory=lambda: int(os.getenv("LOGIN_MAX_FAILURES", "5")))
    login_window_s: int = field(default_factory=lambda: int(os.getenv("LOGIN_WINDOW_SECONDS", "900")))

    @property
    def production(self) -> bool:
        return self.env.lower() == "production"

    @property
    def cookie_secure(self) -> bool:
        return self.production or _bool("COOKIE_SECURE")

    def secret(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        if self.production:
            raise RuntimeError("JWT_SECRET must be set in production")
        # development: a random secret per process (logins do not survive a restart; set JWT_SECRET to keep them)
        log.warning("JWT_SECRET is not set; using a random development secret.")
        self.jwt_secret = secrets.token_urlsafe(48)
        return self.jwt_secret


backend_settings = BackendSettings()
