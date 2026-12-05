"""Adaptive placement test: 10 MCQs generated from the lectures, chooses the case level.

- Questions are generated fresh each time from randomly sampled lecture passages (never a fixed bank).
- Coverage: the 6 lectures the case is built on (IHD, Aorta, Arrhythmia, Valvular 1, Heart Failure,
  Pericardial) always appear, plus 4 other lectures at random.
- Adaptive: difficulty starts at 2 and moves up after a correct answer, down after a wrong one,
  so the order is not easy-to-hard.
- Level = weighted score (each question weighs its difficulty): >=70% hard, >=40% medium, else easy.
"""
from __future__ import annotations

import random

from .config import settings
from .llm import LLM
from .models import PlacementItem, PlacementState
from .rag import KnowledgeBase

ANCHOR_LECTURES = ["IHD", "Aorta", "Arrhythmia", "Valvular 1", "Heart Failure", "Pericardial"]
HARD_AT, MEDIUM_AT = 0.70, 0.40


def _public(item: PlacementItem, index: int, total: int) -> dict:
    return {
        "index": index,
        "total": total,
        "stem": item.q.stem,
        "options": item.q.options,
        "difficulty_hint": None,  # not shown to the student
    }


class PlacementService:
    def __init__(self, kb: KnowledgeBase, llm: LLM, rng: random.Random | None = None):
        self.kb, self.llm = kb, llm
        self.rng = rng or random.Random()

    # ------------------------------------------------------------------ plan
    def _plan(self, total: int) -> list[str]:
        lectures = self.kb.lectures()
        anchors = [l for l in ANCHOR_LECTURES if l in lectures]
        others = [l for l in lectures if l not in anchors]
        self.rng.shuffle(others)
        plan = anchors + others[: max(0, total - len(anchors))]
        plan = plan[:total]
        self.rng.shuffle(plan)
        return plan

    # ------------------------------------------------------------------ API
    async def start(self, session_id: str, total: int | None = None) -> tuple[PlacementState, dict]:
        total = total or settings.placement_questions
        st = PlacementState(session_id=session_id, total=total)
        st.plan = self._plan(total)
        item = await self._make_item(st.plan[0], st.target_difficulty)
        st.items.append(item)
        st.used_lectures = [st.plan[0]]
        return st, _public(item, 0, total)

    async def _make_item(self, lecture: str, difficulty: int) -> PlacementItem:
        chunk = self.kb.sample_chunk(lecture, self.rng)
        q = await self.llm.placement_question(
            excerpt=chunk["text"], lecture=lecture, difficulty=difficulty, rng=self.rng
        )
        q = q.model_copy(update={"topic": q.topic or lecture})
        return PlacementItem(q=q, lecture=lecture, page=chunk["page"])

    async def answer(self, st: PlacementState, choice: int) -> dict:
        """Record the answer to the current question; return the next question or the final result."""
        if st.finished:
            raise ValueError("Placement already finished")
        cur = st.items[-1]
        if cur.chosen is not None:
            raise ValueError("Current question already answered")
        if not 0 <= choice <= 3:
            raise ValueError("choice must be 0-3")
        cur.chosen = choice
        correct = choice == cur.q.correct_index
        st.target_difficulty = min(3, st.target_difficulty + 1) if correct else max(1, st.target_difficulty - 1)

        if len(st.items) >= st.total:
            return self._finish(st)
        lecture = st.plan[len(st.items)]
        item = await self._make_item(lecture, st.target_difficulty)
        st.items.append(item)
        st.used_lectures.append(lecture)
        return {"finished": False, "question": _public(item, len(st.items) - 1, st.total)}

    # ------------------------------------------------------------------ scoring
    @staticmethod
    def score(items: list[PlacementItem]) -> tuple[float, str, list[str]]:
        got = sum(i.q.difficulty for i in items if i.chosen == i.q.correct_index)
        out_of = sum(i.q.difficulty for i in items) or 1
        ratio = got / out_of
        level = "hard" if ratio >= HARD_AT else "medium" if ratio >= MEDIUM_AT else "easy"
        weak: list[str] = []
        for i in items:
            if i.chosen != i.q.correct_index and i.lecture not in weak:
                weak.append(i.lecture)
        return ratio, level, weak

    def _finish(self, st: PlacementState) -> dict:
        ratio, level, weak = self.score(st.items)
        st.finished, st.level, st.score, st.weak_topics = True, level, round(ratio, 3), weak  # type: ignore[assignment]
        return {
            "finished": True,
            "level": level,
            "score_percent": round(ratio * 100),
            "weak_topics": weak,
            "review": [
                {
                    "question": i.q.stem,
                    "options": i.q.options,
                    "your_answer": i.chosen,
                    "correct_index": i.q.correct_index,
                    "correct": i.chosen == i.q.correct_index,
                    "explanation": i.q.explanation,
                    "lecture": f"{i.lecture} lecture, p.{i.page}",
                }
                for i in st.items
            ],
        }
