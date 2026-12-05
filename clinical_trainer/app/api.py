"""FastAPI layer. Run:  uvicorn app.api:app --reload   (docs at http://127.0.0.1:8000/docs)"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from .engine import EngineError
from .llm import LLM, LLMUnavailable
from .models import Answer
from .rag import KnowledgeBase
from .service import NotFound, TrainerService


class PlacementStartReq(BaseModel):
    session_id: str | None = None


class PlacementAnswerReq(BaseModel):
    session_id: str
    choice: int


class CaseStartReq(BaseModel):
    session_id: str | None = None  # use the placement session id to inherit level + weak topics
    mode: str = "teaching"  # teaching | exam
    level: str | None = None  # easy | medium | hard (testing override; normally from placement)
    hidden_stroke: bool | None = None  # medium level: force/skip the hidden-stroke variant


class OrderReq(BaseModel):
    option_id: str


def create_app(service: TrainerService | None = None) -> FastAPI:
    holder: dict[str, TrainerService] = {}
    if service:
        holder["svc"] = service

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if "svc" not in holder:
            kb = KnowledgeBase()
            kb.ensure_ready()
            holder["svc"] = TrainerService(kb, LLM())
        yield

    app = FastAPI(title="AI Clinical Exam Trainer", version="0.1", lifespan=lifespan)

    def svc() -> TrainerService:
        return holder["svc"]

    def guard(fn):
        async def run(*a, **k):
            try:
                return await fn(*a, **k)
            except NotFound as e:
                raise HTTPException(404, str(e))
            except LLMUnavailable as e:
                raise HTTPException(503, str(e))
            except (EngineError, ValueError) as e:
                raise HTTPException(400, str(e))

        return run

    @app.get("/health")
    async def health():
        s = svc()
        return {"ok": True, "llm_configured": s.llm.available, "lecture_chunks": s.kb.count()}

    @app.post("/placement/start")
    async def placement_start(req: PlacementStartReq):
        return await guard(svc().placement_start)(req.session_id)

    @app.post("/placement/answer")
    async def placement_answer(req: PlacementAnswerReq):
        return await guard(svc().placement_answer)(req.session_id, req.choice)

    @app.post("/case/start")
    async def case_start(req: CaseStartReq):
        return await guard(svc().case_start)(req.session_id, req.mode, req.level, req.hidden_stroke)

    @app.get("/case/{sid}")
    async def case_get(sid: str):
        return await guard(svc().get_stage)(sid)

    @app.get("/case/{sid}/search")
    async def case_search(sid: str, q: str = Query(..., min_length=1)):
        async def f():
            return svc().search_orders(sid, q)

        return await guard(f)()

    @app.post("/case/{sid}/order")
    async def case_order(sid: str, req: OrderReq):
        return await guard(svc().place_order)(sid, req.option_id)

    @app.post("/case/{sid}/submit")
    async def case_submit(sid: str, req: Answer):
        return await guard(svc().submit)(sid, req)

    @app.get("/case/{sid}/patient-file")
    async def case_file(sid: str):
        async def f():
            return svc().patient_file(sid)

        return await guard(f)()

    @app.get("/case/{sid}/review")
    async def case_review(sid: str):
        async def f():
            return svc().review(sid)

        return await guard(f)()

    return app


app = create_app()
