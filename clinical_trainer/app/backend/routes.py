"""Placement, case and home-page routes for logged-in users.

Each case/placement route is the same one-liner as in Farah's app/api.py (same paths, same
service method, same error mapping), with three things added around it: the login check, the
ownership check (someone else's session -> 404) and a row in the events table.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from ..case_data import CASE1
from ..engine import EngineError
from ..llm import LLMUnavailable
from ..models import Answer, OptionView
from ..service import NotFound, TrainerService
from .auth import current_user
from .db import CaseSession, PlacementSession, User, new_id
from .events import log_event
from .schemas import (
    LectureImageOut,
    CaseHistoryItem, CaseStageOut, CaseStartReq, MyHistory, MySessions, OrderOut, OrderReq, PatientFile,
    PlacementAnswerOut, PlacementAnswerReq, PlacementHistoryItem, PlacementStartOut, SessionSummary, SubmitOut,
    FinalReview,
)
from .store import acting_as

ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"description": "Not allowed right now (wrong stage, already ordered, budget used up...)"},
    401: {"description": "Not logged in"},
    404: {"description": "Session not found (or it belongs to another user)"},
}

router = APIRouter(dependencies=[Depends(current_user)], responses=ERRORS)


def svc(request: Request) -> TrainerService:
    return request.app.state.svc


# ------------------------------------------------------------------ helpers
def _own(request: Request, model, sid: str, user: User):
    with request.app.state.sf() as db:
        row = db.get(model, sid)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Session not found")
    return row


async def _call(request: Request, user: User, kind: str, sid: str | None, type_: str, payload: dict,
                fn: Callable[[], Awaitable[Any]], alias: dict[str, str] | None = None) -> Any:
    """Run one of Farah's service methods with her error mapping, and log the action."""
    sf = request.app.state.sf
    try:
        with acting_as(user.id, sid, alias):
            out = await fn()
    except HTTPException as e:
        log_event(sf, user.id, kind, sid, type_, {"request": payload, "error": e.detail}, e.status_code)
        raise
    except NotFound as e:
        log_event(sf, user.id, kind, sid, type_, {"request": payload, "error": str(e)}, 404)
        raise HTTPException(404, "Session not found")
    except LLMUnavailable as e:
        log_event(sf, user.id, kind, sid, type_, {"request": payload, "error": str(e)}, 503)
        raise HTTPException(503, str(e))
    except (EngineError, ValueError) as e:
        log_event(sf, user.id, kind, sid, type_, {"request": payload, "error": str(e)}, 400)
        raise HTTPException(400, str(e))
    log_event(sf, user.id, kind, sid, type_, {"request": payload, "result": _summary(out)})
    return out


def _summary(out: Any) -> dict:
    """Small part of the response kept in the events table."""
    if isinstance(out, list):
        return {"count": len(out)}
    if not isinstance(out, dict):
        return {}
    keep = {k: out[k] for k in ("session_id", "finished", "level", "score_percent", "score", "max_so_far",
                                "complete", "clock", "budget_left") if k in out}
    if isinstance(out.get("stage"), dict):
        keep["stage_id"] = out["stage"].get("stage_id")
    if isinstance(out.get("question"), dict):
        keep["question_index"] = out["question"].get("index")
    if isinstance(out.get("grading"), dict):
        keep["grade"] = out["grading"].get("grade")
    return keep


# ------------------------------------------------------------------ placement
@router.post("/placement/start", response_model=PlacementStartOut, tags=["placement"],
             responses={503: {"description": "No LLM available to write questions"}})
async def placement_start(request: Request, user: User = Depends(current_user)):
    sid = new_id()  # always a fresh server-side id (a client-chosen id could collide with someone else's)
    return await _call(request, user, "placement", sid, "placement_start", {},
                       lambda: svc(request).placement_start(sid))


@router.post("/placement/answer", response_model=PlacementAnswerOut, tags=["placement"],
             responses={503: {"description": "No LLM available to write the next question"}})
async def placement_answer(req: PlacementAnswerReq, request: Request, user: User = Depends(current_user)):
    _own(request, PlacementSession, req.session_id, user)
    return await _call(request, user, "placement", req.session_id, "placement_answer", req.model_dump(),
                       lambda: svc(request).placement_answer(req.session_id, req.choice))


# ------------------------------------------------------------------ case
@router.post("/case/start", response_model=CaseStageOut, tags=["case"])
async def case_start(req: CaseStartReq, request: Request, user: User = Depends(current_user)):
    cid = new_id()  # every case gets its own id, so one placement can start several cases
    alias = None
    if req.placement_id:
        _own(request, PlacementSession, req.placement_id, user)
        alias = {cid: req.placement_id}  # Farah's case_start reads the placement through this id
    return await _call(request, user, "case", cid, "case_start", req.model_dump(),
                       lambda: svc(request).case_start(cid, req.mode, req.level, req.hidden_stroke), alias)


@router.get("/case/{sid}", response_model=CaseStageOut, tags=["case"])
async def case_get(sid: str, request: Request, user: User = Depends(current_user)):
    _own(request, CaseSession, sid, user)
    return await _call(request, user, "case", sid, "case_get", {}, lambda: svc(request).get_stage(sid))


@router.post("/case/{sid}/resume", response_model=CaseStageOut, tags=["case"])
async def case_resume(sid: str, request: Request, user: User = Depends(current_user)):
    """Continue an unfinished case (from the home page). Same answer as GET /case/{id}."""
    row = _own(request, CaseSession, sid, user)
    if row.status == "finished":
        log_event(request.app.state.sf, user.id, "case", sid, "case_resume", {"error": "finished"}, 400)
        raise HTTPException(400, "This case is finished; open its review instead")
    return await _call(request, user, "case", sid, "case_resume", {}, lambda: svc(request).get_stage(sid))


@router.get("/case/{sid}/search", response_model=list[OptionView], tags=["case"])
async def case_search(sid: str, request: Request, q: str = Query(..., min_length=1),
                      user: User = Depends(current_user)):
    _own(request, CaseSession, sid, user)

    async def f():
        return svc(request).search_orders(sid, q)

    return await _call(request, user, "case", sid, "case_search", {"q": q}, f)


@router.post("/case/{sid}/order", response_model=OrderOut, tags=["case"])
async def case_order(sid: str, req: OrderReq, request: Request, user: User = Depends(current_user)):
    _own(request, CaseSession, sid, user)
    return await _call(request, user, "case", sid, "case_order", req.model_dump(),
                       lambda: svc(request).place_order(sid, req.option_id))


@router.post("/case/{sid}/submit", response_model=SubmitOut, tags=["case"])
async def case_submit(sid: str, req: Answer, request: Request, user: User = Depends(current_user)):
    _own(request, CaseSession, sid, user)
    return await _call(request, user, "case", sid, "case_submit", req.model_dump(),
                       lambda: svc(request).submit(sid, req))


@router.get("/case/{sid}/patient-file", response_model=PatientFile, tags=["case"])
async def case_file(sid: str, request: Request, user: User = Depends(current_user)):
    _own(request, CaseSession, sid, user)

    async def f():
        return svc(request).patient_file(sid)

    return await _call(request, user, "case", sid, "case_patient_file", {}, f)


@router.get("/case/{sid}/review", response_model=FinalReview, tags=["case"])
async def case_review(sid: str, request: Request, user: User = Depends(current_user)):
    _own(request, CaseSession, sid, user)

    async def f():
        return svc(request).review(sid)

    return await _call(request, user, "case", sid, "case_review", {}, f)


# ------------------------------------------------------------------ home page
def _case_progress(row: CaseSession) -> str:
    if row.status == "finished":
        return "Finished"
    stage = CASE1.stages.get((row.state or {}).get("stage_id", ""))
    return stage.title if stage else "In progress"


def _placement_progress(row: PlacementSession) -> str:
    st = row.state or {}
    if row.finished_at:
        return "Finished"
    answered = sum(1 for i in st.get("items", []) if i.get("chosen") is not None)
    return f"Question {min(answered + 1, st.get('total', 10))} of {st.get('total', 10)}"


@router.get("/me/sessions", response_model=MySessions, tags=["home"])
def my_sessions(request: Request, user: User = Depends(current_user)):
    """All placement tests and cases of the user, newest first, split into in progress / finished."""
    with request.app.state.sf() as db:
        cases = db.scalars(select(CaseSession).where(CaseSession.user_id == user.id)).all()
        pls = db.scalars(select(PlacementSession).where(PlacementSession.user_id == user.id)).all()
    items = [
        SessionSummary(kind="case", id=c.id, status=c.status, mode=c.mode, level=c.level,
                       score=c.score, max_score=c.max_score, progress=_case_progress(c),
                       started_at=c.started_at, finished_at=c.finished_at)
        for c in cases
    ] + [
        SessionSummary(kind="placement", id=p.id, status="finished" if p.finished_at else "in_progress",
                       level=p.level, score=round(p.score * 100) if p.score is not None else None,
                       progress=_placement_progress(p), started_at=p.created_at, finished_at=p.finished_at)
        for p in pls
    ]
    items.sort(key=lambda s: s.finished_at or s.started_at, reverse=True)
    # exam-mode scores stay hidden until the case is finished
    for s in items:
        if s.kind == "case" and s.mode == "exam" and s.status == "in_progress":
            s.score = s.max_score = None
    return MySessions(in_progress=[s for s in items if s.status == "in_progress"],
                      finished=[s for s in items if s.status == "finished"])


@router.get("/me/history", response_model=MyHistory, tags=["home"])
def my_history(request: Request, user: User = Depends(current_user)):
    """Finished placement results and case scores, newest first."""
    with request.app.state.sf() as db:
        cases = db.scalars(select(CaseSession).where(CaseSession.user_id == user.id, CaseSession.status == "finished")
                           .order_by(CaseSession.finished_at.desc())).all()
        pls = db.scalars(select(PlacementSession).where(PlacementSession.user_id == user.id,
                                                        PlacementSession.finished_at.is_not(None))
                         .order_by(PlacementSession.finished_at.desc())).all()
    return MyHistory(
        placements=[PlacementHistoryItem(id=p.id, level=p.level, score_percent=round((p.score or 0) * 100),
                                         weak_topics=p.weak_topics or [], finished_at=p.finished_at) for p in pls],
        cases=[CaseHistoryItem(id=c.id, mode=c.mode, level=c.level, score=c.score, max_score=c.max_score,
                               percent=round(100 * c.score / c.max_score) if c.max_score else 0,
                               outcome=(c.state or {}).get("outcome_summary"), started_at=c.started_at,
                               finished_at=c.finished_at) for c in cases],
    )


# ------------------------------------------------------------------ lecture images
def _image_row(request: Request, image_id: str) -> dict:
    from ..pg_store import get_image

    row = get_image(request.app.state.sf.kw["bind"], image_id)
    if row is None:
        raise HTTPException(404, "image not found")
    return row


@router.get("/images/{image_id}", tags=["images"], response_class=FileResponse,
            responses={200: {"content": {"image/png": {}}}})
async def image_file(image_id: str, request: Request, user: User = Depends(current_user)):
    """The picture itself (PNG). The case stores image ids, never file paths."""
    from ..lecture_images import ROOT

    path = (ROOT / _image_row(request, image_id)["file_path"]).resolve()
    if not path.is_file() or not path.is_relative_to(ROOT.resolve()):
        raise HTTPException(404, "image file missing")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/images/{image_id}/info", response_model=LectureImageOut, tags=["images"])
async def image_info(image_id: str, request: Request, user: User = Depends(current_user)):
    """Where the picture comes from and the findings text the team wrote (never LLM text).
    `verified` stays false until Dr. Mohamed has checked the findings."""
    r = _image_row(request, image_id)
    return {
        "id": r["id"], "lecture": r["lecture_id"], "page": r["page"], "modality": r["modality"], "view": r["view"],
        "caption": r["caption"], "findings": r["findings"], "verified": bool(r["verified_by"]),
        "verified_by": r["verified_by"], "source_type": r["source_type"], "license": r["license"],
        "width": r["width"], "height": r["height"], "case_use": r["case_use"] or {},
    }
