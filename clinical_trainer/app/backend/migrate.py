"""Run Alembic migrations from code (used at startup when DB_AUTO_MIGRATE=1, and by tests)."""
from __future__ import annotations

from alembic import command
from alembic.config import Config

from ..config import ROOT


def upgrade_head(url: str) -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = url
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "head")
