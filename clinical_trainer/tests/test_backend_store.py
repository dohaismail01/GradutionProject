"""Database store: Farah's state round-trips through SQL and survives a new service instance."""
import asyncio

from app.backend.db import CaseSession, make_engine, make_session_factory
from app.backend.migrate import upgrade_head
from app.backend.store import SqlStore, acting_as
from app.llm import LLM
from app.models import Answer
from app.service import TrainerService
from tests.fakes import make_fake


def run(c):
    return asyncio.run(c)


def test_migrations_and_sql_store_survive_restart(kb, tmp_path):
    url = f"sqlite:///{(tmp_path / 'a.db').as_posix()}"
    upgrade_head(url)
    sf = make_session_factory(make_engine(url))
    svc = TrainerService(kb, LLM(make_fake(), output_mode="prompted"), store=SqlStore(sf))
    with acting_as(None):
        r = run(svc.case_start("case1", "teaching", "easy"))
        run(svc.place_order("case1", "ecg"))
    # "restart": brand-new engine, store and service on the same database file
    sf2 = make_session_factory(make_engine(url))
    svc2 = TrainerService(kb, LLM(make_fake(), output_mode="prompted"), store=SqlStore(sf2))
    out = run(svc2.submit("case1", Answer()))
    assert r["stage"]["stage_id"] == "triage" and out["stage"]["stage_id"] == "loading"
    with sf2() as db:
        row = db.get(CaseSession, "case1")
        assert row.status == "in_progress" and row.mode == "teaching" and row.max_score > 0
