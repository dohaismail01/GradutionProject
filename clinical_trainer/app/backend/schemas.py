"""Response models for the frontend contract (OpenAPI -> TypeScript).

They describe the dicts Farah's `TrainerService` already returns; nothing is computed here.
`extra="allow"` means a new field she adds later is passed through instead of dropped.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from ..models import OptionView, StageView, VitalsView

# SQLite gives back dates without a timezone: they are UTC, so say so (ISO 8601 with "Z" / "+00:00")
UTCDateTime = Annotated[datetime, AfterValidator(lambda d: d if d.tzinfo else d.replace(tzinfo=timezone.utc))]

GradeLabel = Literal["Ideal", "Acceptable", "Not useful", "Harmful"]


class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


# ------------------------------------------------------------------ requests
class CaseStartReq(BaseModel):
    placement_id: str | None = Field(None, description="Finished placement test to take the level + weak topics from")
    mode: Literal["teaching", "exam"] = "teaching"
    level: Literal["easy", "medium", "hard"] | None = Field(
        None, description="Skip placement and choose a level (also overrides the placement level)")
    hidden_stroke: bool | None = Field(None, description="Testing only: force the medium-level hidden-stroke variant")


class PlacementAnswerReq(BaseModel):
    session_id: str
    choice: int = Field(ge=0, le=3, description="Index 0-3 of the chosen option")


class OrderReq(BaseModel):
    option_id: str


# ------------------------------------------------------------------ placement
class PlacementQuestionOut(_Open):
    index: int
    total: int
    stem: str
    options: list[str]
    difficulty_hint: None = None


class PlacementReviewItem(_Open):
    question: str
    options: list[str]
    your_answer: int | None
    correct_index: int
    correct: bool
    explanation: str
    lecture: str


class PlacementStartOut(_Open):
    session_id: str
    question: PlacementQuestionOut


class PlacementAnswerOut(_Open):
    session_id: str
    finished: bool
    question: PlacementQuestionOut | None = Field(None, description="Next question (when finished is false)")
    level: Literal["easy", "medium", "hard"] | None = Field(None, description="When finished")
    score_percent: int | None = None
    weak_topics: list[str] | None = None
    review: list[PlacementReviewItem] | None = None


# ------------------------------------------------------------------ case
class MoveItem(_Open):
    label: str
    grade: GradeLabel
    points: int
    feedback: str
    ideal_better: str | None = None
    citations: list[str] = []
    missed: bool = False


class TeachingMove(_Open):
    """Teaching mode (and any move after the case is complete): grades, points, feedback."""

    stage: str
    points: int
    max_points: int
    items: list[MoveItem]
    consequence: str | None = None
    justification_feedback: str | None = None


class ExamMove(_Open):
    """Exam mode: the answer is recorded, nothing is graded until the final review."""

    stage: str
    recorded: list[str]
    consequence: str | None = None
    note: str


class ReviewJustification(_Open):
    text: str | None
    score: int | None
    comment: str | None


class IdealReasonOut(_Open):
    label: str = Field(description="The same text as in ideal_path")
    why: str
    citations: list[str] = []


class ReviewMove(_Open):
    stage: str
    your_choices: list[MoveItem]
    ideal_path: list[str]
    ideal_reasons: list[IdealReasonOut] = Field([], description="Why each ideal_path line is ideal. Empty for ranking stages and for cases finished before this field was added")
    points: int
    max_points: int
    consequence: str | None = None
    justification: ReviewJustification | None = None


class FinalReview(_Open):
    final_score: int
    maximum: int
    percent: int
    justification_score: int
    justification_max: int
    outcome: str | None = None
    moves: list[ReviewMove]


class CaseStatus(_Open):
    session_id: str
    mode: Literal["teaching", "exam"]
    level: Literal["easy", "medium", "hard"]
    clock: str
    minutes_since_arrival: int
    vitals: VitalsView
    score: int | None = Field(description="null in Exam mode until the case is complete")
    max_so_far: int | None = Field(description="null in Exam mode until the case is complete")
    complete: bool


class CaseStageOut(CaseStatus):
    stage: StageView | None = Field(None, description="null when the case is complete")
    review: FinalReview | None = Field(None, description="Only when the case is complete")


class OrderGrading(_Open):
    label: str
    grade: GradeLabel
    points: int
    feedback: str
    ideal_better: str | None = None


class OrderOut(CaseStatus):
    result: str
    budget_left: int | None
    grading: OrderGrading | None = Field(None, description="Teaching mode only")


class SubmitOut(CaseStatus):
    move: TeachingMove | ExamMove | None = None
    stage: StageView | None = None
    review: FinalReview | None = None


class PatientFileResult(_Open):
    test: str
    ordered_at_min: int
    status: Literal["resulted", "pending"]
    result: str


class PatientFile(_Open):
    clock: str
    minutes_since_arrival: int
    vitals: VitalsView
    results: list[PatientFileResult]
    actions: list[str]


# ------------------------------------------------------------------ home page
class SessionSummary(BaseModel):
    kind: Literal["placement", "case"]
    id: str
    status: Literal["in_progress", "finished"]
    mode: Literal["teaching", "exam"] | None = None
    level: Literal["easy", "medium", "hard"] | None = None
    score: int | float | None = Field(None, description="case: points; placement: percent")
    max_score: int | None = None
    progress: str = Field(description="Short text for the card, e.g. 'Question 4 of 10' or 'Reperfusion'")
    started_at: UTCDateTime
    finished_at: UTCDateTime | None = None


class MySessions(BaseModel):
    in_progress: list[SessionSummary]
    finished: list[SessionSummary]


class PlacementHistoryItem(BaseModel):
    id: str
    level: Literal["easy", "medium", "hard"]
    score_percent: int
    weak_topics: list[str]
    finished_at: UTCDateTime


class CaseHistoryItem(BaseModel):
    id: str
    mode: Literal["teaching", "exam"]
    level: Literal["easy", "medium", "hard"]
    score: int
    max_score: int
    percent: int
    outcome: str | None = None
    started_at: UTCDateTime
    finished_at: UTCDateTime


class MyHistory(BaseModel):
    placements: list[PlacementHistoryItem]
    cases: list[CaseHistoryItem]


class HealthOut(BaseModel):
    ok: bool
    database: bool
    fake_llm: bool
    llm_configured: bool
    model: str | None
    fallback_model: str | None
    lecture_chunks: int


__all__ = ["OptionView"]


class LectureImageOut(_Open):
    id: str
    lecture: str
    page: int
    modality: str
    view: str | None = None
    caption: str | None = None
    findings: str | None = Field(None, description="Written by the team; starts with UNVERIFIED until checked")
    verified: bool
    verified_by: str | None = None
    source_type: str
    license: str | None = None
    width: int
    height: int
    case_use: dict = {}
