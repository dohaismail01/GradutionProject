"""The events table: one row per API action (history + debugging)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import sessionmaker

from .db import Event

log = logging.getLogger("clinical_trainer.backend")


def log_event(sf: sessionmaker, user_id: str | None, kind: str | None, session_id: str | None, type_: str,
              payload: dict[str, Any] | None = None, status_code: int = 200) -> None:
    try:
        with sf() as db, db.begin():
            db.add(Event(user_id=user_id, session_kind=kind, session_id=session_id, type=type_,
                         status_code=status_code, payload=payload or {}))
    except Exception as e:  # logging must never break a request
        log.warning("could not write event %s: %s", type_, e)
