"""Application service: sessions, modes (Teaching / Exam), and the glue between API, graph and engine.

State lives behind `Store` so a teammate can swap the in-memory dict for PostgreSQL (the models
are plain Pydantic, so `model_dump_json()` / `model_validate_json()` round-trip them).
"""
from __future__ import annotations

import asyncio
import uuid
from typing import Protocol

from . import engine
from .case_data import CASE1
from .graph import Deps, advance, build_view, present
from .llm import LLM
from .models import GRADE_LABEL, Answer, CaseSpec, CaseState, Move, PlacementState
from .placement import PlacementService
from .rag import KnowledgeBase


class Store(Protocol):
    def get_placement(self, sid: str) -> PlacementState | None: ...
    def save_placement(self, st: PlacementState) -> None: ...
    def get_case(self, sid: str) -> CaseState | None: ...
    def save_case(self, st: CaseState) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self.placements: dict[str, str] = {}
        self.cases: dict[str, str] = {}

    # stored as JSON to prove the models round-trip (and to mimic a DB column)
    def get_placement(self, sid):
        raw = self.placements.get(sid)
        return PlacementState.model_validate_json(raw) if raw else None

    def save_placement(self, st):
        self.placements[st.session_id] = st.model_dump_json()

    def get_case(self, sid):
        raw = self.cases.get(sid)
        return CaseState.model_validate_json(raw) if raw else None

    def save_case(self, st):
        self.cases[st.session_id] = st.model_dump_json()


class NotFound(KeyError):
    pass


class TrainerService:
    def __init__(self, kb: KnowledgeBase, llm: LLM, case: CaseSpec = CASE1, store: Store | None = None):
        self.kb, self.llm, self.case = kb, llm, case
        self.store = store or MemoryStore()
        self.deps = Deps(case=case, kb=kb, llm=llm)
        try:  # GraphRAG: BM25 + vectors + knowledge graph; never stops the app, plain vector search is the fallback
            from .knowledge.loader import cached_retrieval

            self.deps.kg, self.deps.retriever = cached_retrieval(kb)
        except Exception as e:
            import logging

            logging.getLogger("clinical_trainer").warning("hybrid retrieval unavailable (%s); using vector search", e)
        self.placement = PlacementService(kb, llm)
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, sid: str) -> asyncio.Lock:
        return self._locks.setdefault(sid, asyncio.Lock())

    # ================================================================== placement
    async def placement_start(self, session_id: str | None = None) -> dict:
        sid = session_id or uuid.uuid4().hex[:12]
        st, q = await self.placement.start(sid)
        self.store.save_placement(st)
        return {"session_id": sid, "question": q}

    async def placement_answer(self, session_id: str, choice: int) -> dict:
        async with self._lock(session_id):
            st = self.store.get_placement(session_id)
            if st is None:
                raise NotFound("placement session not found")
            res = await self.placement.answer(st, choice)
            self.store.save_placement(st)
            return {"session_id": session_id, **res}

    # ================================================================== case
    def _case(self, sid: str) -> CaseState:
        cs = self.store.get_case(sid)
        if cs is None:
            raise NotFound("case session not found")
        return cs

    def _status(self, cs: CaseState) -> dict:
        teaching = cs.mode == "teaching" or cs.status == "complete"
        return {
            "session_id": cs.session_id,
            "mode": cs.mode,
            "level": cs.level,
            "clock": engine.clock_label(cs),
            "minutes_since_arrival": cs.clock_min,
            "vitals": engine.vitals_view(cs).model_dump(),
            "score": cs.score if teaching else None,
            "max_so_far": cs.max_so_far if teaching else None,
            "complete": cs.status == "complete",
        }

    def _public_move(self, cs: CaseState, mv: Move | None) -> dict | None:
        if mv is None:
            return None
        if cs.mode == "teaching" or cs.status == "complete":
            return {
                "stage": mv.stage_title,
                "points": mv.points,
                "max_points": mv.max_points,
                "items": [
                    {
                        "label": i.label,
                        "grade": GRADE_LABEL[i.grade],
                        "points": i.points,
                        "feedback": i.feedback,
                        "ideal_better": i.ideal_better,
                        "citations": i.citations,
                        "missed": i.kind == "missed",
                    }
                    for i in mv.items
                ],
                "consequence": mv.consequence,
                "justification_feedback": mv.justification_comment,
            }
        # Exam mode: everything is held until the final review
        return {
            "stage": mv.stage_title,
            "recorded": [i.label for i in mv.items if i.kind == "chosen"],
            "consequence": mv.consequence,
            "note": "Answer recorded. Grades are shown in the final review.",
        }

    async def case_start(
        self, session_id: str | None = None, mode: str = "teaching", level: str | None = None,
        hidden_stroke: bool | None = None,
    ) -> dict:
        weak: list[str] = []
        if session_id:
            pl = self.store.get_placement(session_id)
            if pl and pl.finished:
                level = level or pl.level
                weak = pl.weak_topics
        if level is None:
            raise ValueError("Finish the placement test first, or pass an explicit level (easy/medium/hard).")
        if level not in ("easy", "medium", "hard"):
            raise ValueError("level must be easy, medium or hard")
        if mode not in ("teaching", "exam"):
            raise ValueError("mode must be teaching or exam")
        cs = engine.new_case(self.case, level, mode, hidden_stroke=hidden_stroke, weak_topics=weak,
                             session_id=session_id)
        view = await present(self.deps, cs)
        self.store.save_case(cs)
        return {**self._status(cs), "stage": view.model_dump()}

    async def get_stage(self, sid: str) -> dict:
        cs = self._case(sid)
        if cs.status == "complete":
            return {**self._status(cs), "stage": None, "review": engine.final_review(cs)}
        return {**self._status(cs), "stage": build_view(cs, self.case).model_dump()}

    def search_orders(self, sid: str, query: str) -> list[dict]:
        cs = self._case(sid)
        return [o.model_dump() for o in engine.search_orders(cs, self.case, query)]

    async def place_order(self, sid: str, option_id: str) -> dict:
        async with self._lock(sid):
            cs = self._case(sid)
            item, shown = engine.place_order(cs, self.case, option_id)
            self.store.save_case(cs)
            res = {**self._status(cs), "result": shown, "budget_left": engine.budget_left(cs, self.case)}
            if cs.mode == "teaching":
                res["grading"] = {
                    "label": item.label, "grade": GRADE_LABEL[item.grade], "points": item.points,
                    "feedback": item.feedback, "ideal_better": item.ideal_better,
                }
            return res

    async def submit(self, sid: str, answer: Answer) -> dict:
        """Submit the answer for the current stage (for order stages: finish ordering)."""
        async with self._lock(sid):
            cs = self._case(sid)
            out = await advance(self.deps, cs, answer)
            self.store.save_case(cs)
            res = {**self._status(cs), "move": self._public_move(cs, out.move), "complete": out.complete}
            if out.complete:
                res["review"] = out.review
                res["stage"] = None
            else:
                res["stage"] = out.stage.model_dump() if out.stage else None
            return res

    def patient_file(self, sid: str) -> dict:
        return engine.patient_file(self._case(sid))

    def review(self, sid: str) -> dict:
        cs = self._case(sid)
        if cs.status != "complete":
            raise ValueError("The review is available when the case is complete")
        return engine.final_review(cs)
