"""Database implementation of Farah's `Store` interface (app/service.py).

Her service calls `get_/save_placement` and `get_/save_case` with Pydantic state only. Two bits of
request context are passed alongside with context variables, so her code stays unchanged:

- the logged-in user, written as the owner when a session row is first created;
- a "placement alias": the backend gives every new case its own id, and while that case starts,
  `get_placement(<new case id>)` returns the placement it came from. Farah's `case_start` then
  reads the level + weak topics as usual, and one placement can be used for several cases.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from sqlalchemy.orm import sessionmaker

from ..models import CaseState, PlacementState
from .db import CaseSession, PlacementSession, utcnow

_current_user: ContextVar[str | None] = ContextVar("current_user", default=None)
_current_session: ContextVar[str | None] = ContextVar("current_session", default=None)
_placement_alias: ContextVar[dict[str, str] | None] = ContextVar("placement_alias", default=None)


def current_user_id() -> str | None:
    return _current_user.get()


def current_session_id() -> str | None:
    return _current_session.get()


@contextmanager
def acting_as(user_id: str | None, session_id: str | None = None, alias: dict[str, str] | None = None) -> Iterator[None]:
    """Run Farah's service on behalf of a user (and optionally a session) for the duration of the block."""
    t1, t2, t3 = _current_user.set(user_id), _current_session.set(session_id), _placement_alias.set(alias)
    try:
        yield
    finally:
        _current_user.reset(t1)
        _current_session.reset(t2)
        _placement_alias.reset(t3)


def _case_status(st: CaseState) -> str:
    return "finished" if st.status == "complete" else "in_progress"


class SqlStore:
    """PostgreSQL / SQLite store. Sessions survive a server restart."""

    def __init__(self, session_factory: sessionmaker):
        self.sf = session_factory

    # ------------------------------------------------------------------ placement
    def get_placement(self, sid: str) -> PlacementState | None:
        real = (_placement_alias.get() or {}).get(sid, sid)
        with self.sf() as db:
            row = db.get(PlacementSession, real)
            return PlacementState.model_validate(row.state) if row else None

    def save_placement(self, st: PlacementState) -> None:
        with self.sf() as db, db.begin():
            row = db.get(PlacementSession, st.session_id)
            if row is None:
                row = PlacementSession(id=st.session_id, user_id=_current_user.get(), state={})
                db.add(row)
            row.state = st.model_dump(mode="json")
            row.level = st.level
            row.score = st.score
            row.weak_topics = list(st.weak_topics)
            if st.finished and row.finished_at is None:
                row.finished_at = utcnow()

    # ------------------------------------------------------------------ case
    def get_case(self, sid: str) -> CaseState | None:
        with self.sf() as db:
            row = db.get(CaseSession, sid)
            return CaseState.model_validate(row.state) if row else None

    def save_case(self, st: CaseState) -> None:
        with self.sf() as db, db.begin():
            row = db.get(CaseSession, st.session_id)
            if row is None:
                row = CaseSession(
                    id=st.session_id, user_id=_current_user.get(),
                    placement_id=(_placement_alias.get() or {}).get(st.session_id),
                    mode=st.mode, level=st.level, state={},
                )
                db.add(row)
            row.state = st.model_dump(mode="json")
            row.status = _case_status(st)
            row.score = st.score
            row.max_score = st.max_so_far
            row.updated_at = utcnow()
            if row.status == "finished" and row.finished_at is None:
                row.finished_at = utcnow()
