"""The backend API: accounts + database + Farah's AI part.

Run:   uvicorn app.backend.main:app --reload        (docs at http://127.0.0.1:8000/docs)
Fake:  set FAKE_LLM=1 (no API key, no cost)       -> or double-click "Run Backend.bat"
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from ..config import settings as ai_settings
from ..rag import make_embedder
from ..service import TrainerService
from . import auth, routes
from .config import BackendSettings, backend_settings
from .db import make_engine, make_session_factory
from .llm_setup import build_backend_llm
from .migrate import upgrade_head
from .schemas import HealthOut
from .store import SqlStore

log = logging.getLogger("clinical_trainer.backend")


def create_backend_app(
    service: TrainerService | None = None,
    session_factory: sessionmaker | None = None,
    cfg: BackendSettings | None = None,
) -> FastAPI:
    """`service` / `session_factory` can be injected by tests; otherwise built from .env at startup."""
    cfg = cfg or backend_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "sf", None) is None:
            if cfg.auto_migrate:
                upgrade_head(cfg.database_url)
            app.state.sf = make_session_factory(make_engine(cfg.database_url))
        if getattr(app.state, "svc", None) is None:
            # fake mode is fully offline: lexical hash embedder, no model download
            # lecture store: pgvector when DATABASE_URL is PostgreSQL, else ChromaDB files (VECTOR_STORE)
            from ..pg_store import make_knowledge_base

            kb = make_knowledge_base(cfg.database_url, make_embedder("hash" if cfg.fake_llm else None))
            kb.ensure_ready()
            llm = build_backend_llm(app.state.sf, cfg.fake_llm)
            app.state.svc = TrainerService(kb, llm, store=SqlStore(app.state.sf))
        if getattr(app.state, "images", None) is None and cfg.lecture_images:
            try:  # lecture image store: extracted once, then image nodes go into the knowledge graph
                from ..lecture_images import ensure_store

                svc = app.state.svc
                app.state.images = ensure_store(app.state.sf.kw["bind"], svc.deps.kg,
                                                getattr(svc.kb, "embedder", None))
            except Exception as e:  # images are an add-on: the case still runs without them
                log.warning("lecture images unavailable: %s", e)
                app.state.images = []
        mode = "FAKE (offline, free)" if cfg.fake_llm else (ai_settings.model_id if app.state.svc.llm.available else "none")
        log.warning("Backend ready. LLM: %s | DB: %s", mode, cfg.database_url.split("@")[-1])
        yield

    app = FastAPI(
        title="AI Clinical Exam Trainer API",
        version="1.0",
        lifespan=lifespan,
        description="Backend for the React frontend. Log in first (the cookie is sent automatically "
                    "when you use `credentials: 'include'`).",
    )
    app.state.sf = session_factory
    app.state.svc = service
    app.state.login_limiter = auth.LoginLimiter(cfg.login_max_failures, cfg.login_window_s)
    app.state.cfg = cfg

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,  # needed for the login cookie
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health", response_model=HealthOut, tags=["system"])
    def health(request: Request):
        db_ok = True
        try:
            with request.app.state.sf() as db:
                db.execute(text("select 1"))
        except Exception:
            db_ok = False
        s: TrainerService = request.app.state.svc
        return HealthOut(
            ok=db_ok, database=db_ok, fake_llm=cfg.fake_llm, llm_configured=s.llm.available,
            model="fake" if cfg.fake_llm else ai_settings.model_id,
            fallback_model=None if cfg.fake_llm else ai_settings.fallback_model_id,
            lecture_chunks=s.kb.count(),
        )

    app.include_router(auth.router)
    app.include_router(routes.router)
    return app


app = create_backend_app()
