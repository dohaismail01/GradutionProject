"""Pydantic models: case blueprint, clinical state, placement test, LLM structured outputs."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

Grade = Literal["ideal", "acceptable", "not_useful", "harmful"]
POINTS: dict[str, int] = {"ideal": 3, "acceptable": 1, "not_useful": -1, "harmful": -3}
MISSED_IDEAL = -1
GRADE_LABEL = {"ideal": "Ideal", "acceptable": "Acceptable", "not_useful": "Not useful", "harmful": "Harmful"}

Level = Literal["easy", "medium", "hard"]
Mode = Literal["teaching", "exam"]
StageKind = Literal["orders", "multi", "single", "rank", "info"]

# A condition is a dict matched against state flags (+ special keys clock_gt / clock_lt).
# value may be a scalar (equality) or a list (membership).
Cond = dict[str, Any]


# =========================================================================== case blueprint
class Effects(BaseModel):
    flags: dict[str, Any] = Field(default_factory=dict)
    time_min: int = 0
    vitals: dict[str, Any] = Field(default_factory=dict)  # new target vitals (partial)
    settle_min: int = 10  # minutes over which vitals move to the target


class Outcome(BaseModel):
    """What happens if this option is chosen under `when`. First matching outcome wins."""

    when: Cond = Field(default_factory=dict)
    grade: Grade
    feedback: str
    ideal_better: str | None = None  # for Acceptable: why Ideal is better
    result: str | None = None  # test result / consequence text shown to the student
    result_delay_min: int = 0  # result not available until this many minutes after ordering
    effects: Effects = Field(default_factory=Effects)


class Option(BaseModel):
    id: str
    label: str
    anchor: str = ""  # faculty lecture the grading traces to
    group: str | None = None  # alternatives (e.g. clopidogrel / ticagrelor): one ideal pick satisfies the group
    needs_review: bool = False  # grading not directly from a lecture -> flag for Dr. Mohamed
    keywords: str = ""  # extra search terms for the order search box
    available_when: Cond = Field(default_factory=dict)
    outcomes: list[Outcome]


class Text(BaseModel):
    when: Cond = Field(default_factory=dict)
    text: str


class Route(BaseModel):
    when: Cond = Field(default_factory=dict)
    goto: str  # stage id or "END"


class Justification(BaseModel):
    prompt: str
    rubric: list[Text]  # key points the answer should contain (matched on `when`)


class Stage(BaseModel):
    id: str
    title: str
    kind: StageKind
    prompt: str
    narrative: list[Text]  # first matching text is shown
    options: list[Option] = Field(default_factory=list)
    budget: int | None = None  # orders: maximum number of tests
    min_select: int = 1
    max_select: int | None = None
    rank_ideal: list[str] = Field(default_factory=list)  # ids, ideal order (kind == rank)
    time_min: int = 0  # time that passes when the stage is submitted
    on_enter: Effects | None = None  # patient changes when the stage opens (e.g. VF alarm, day-3 shock)
    justification: Justification | None = None
    routes: list[Route]
    phase: str = ""
    # Scoring role (scoring design, Prompt 10):
    #   core         standard care on the ideal path; its maximum always counts
    #   complication a scripted event the student did not cause (VF, day-3 rupture); scored normally
    #   rescue       reached only because of the student's own Harmful choice (ICH, tamponade);
    #                adds nothing to the maximum and earns no positive points
    role: Literal["core", "complication", "rescue"] = "core"
    # rescue stages: the core stages the patient never reaches because of the harmful choice.
    # Their maximum stays in the total and is charged to that choice ("forfeited care").
    forfeits: list[str] = Field(default_factory=list)


class CaseSpec(BaseModel):
    id: str
    title: str
    start_stage: str
    arrival_vitals: dict[str, Any]
    stages: dict[str, Stage]

    @model_validator(mode="after")
    def _check(self) -> "CaseSpec":
        ids = set(self.stages)
        if self.start_stage not in ids:
            raise ValueError("start_stage missing")
        for s in self.stages.values():
            for r in s.routes:
                if r.goto != "END" and r.goto not in ids:
                    raise ValueError(f"{s.id}: route to unknown stage {r.goto}")
            if s.kind != "info" and not s.options:
                raise ValueError(f"{s.id}: no options")
            for o in s.options:
                if not o.outcomes or o.outcomes[-1].when:
                    raise ValueError(f"{s.id}/{o.id}: last outcome must be an unconditional default")
            for f in s.forfeits:
                if f not in ids:
                    raise ValueError(f"{s.id}: forfeits unknown stage {f}")
            if s.kind == "rank" and sorted(s.rank_ideal) != sorted(o.id for o in s.options):
                raise ValueError(f"{s.id}: rank_ideal must list every option")
        return self


# =========================================================================== runtime state
class Vitals(BaseModel):
    hr: int = 92
    sys: int = 138
    dia: int = 86
    rr: int = 20
    spo2: int = 96
    temp: float = 36.8
    rhythm: str = "Sinus"


class VitalsTrack(BaseModel):
    start: dict[str, Any]
    target: dict[str, Any]
    t0: int = 0
    settle_min: int = 1


class ResultEntry(BaseModel):
    option_id: str
    label: str
    ordered_at: int
    ready_at: int
    text: str
    stage_id: str


class GradedItem(BaseModel):
    option_id: str
    label: str
    grade: Grade
    points: int
    feedback: str
    ideal_better: str | None = None
    anchor: str = ""
    citations: list[str] = Field(default_factory=list)
    kind: Literal["chosen", "missed", "forfeited"] = "chosen"
    delayed: bool = False  # right answer chosen only after a wrong one at the same decision point


class Move(BaseModel):
    stage_id: str
    stage_title: str
    clock_start: int
    clock_end: int
    items: list[GradedItem]
    points: int
    max_points: int
    ideal_labels: list[str]
    justification_text: str | None = None
    justification_score: int | None = None
    justification_comment: str | None = None
    consequence: str | None = None
    role: Literal["core", "complication", "rescue", "forfeited"] = "core"
    capped_points: int = 0  # positive points above the stage maximum that were not counted
    caused_by: str | None = None  # rescue / forfeited: the harmful choice that led here


class CaseState(BaseModel):
    session_id: str
    case_id: str
    level: Level
    mode: Mode
    flags: dict[str, Any]
    clock_min: int = 0
    vitals: VitalsTrack
    stage_id: str
    status: Literal["active", "complete"] = "active"
    score: int = 0
    max_so_far: int = 0
    just_score: int = 0
    just_max: int = 0
    history: list[Move] = Field(default_factory=list)
    results: list[ResultEntry] = Field(default_factory=list)
    done_actions: list[str] = Field(default_factory=list)  # patient file: "what was done"
    # in-progress stage (orders are placed one at a time)
    stage_orders: list[str] = Field(default_factory=list)
    stage_items: list[GradedItem] = Field(default_factory=list)
    stage_clock_start: int = 0
    stage_points: int = 0
    stage_max: int = 0  # what this stage adds to the case maximum (0 for a retry or a rescue stage)
    stage_cap: int = 0  # ceiling on positive points in this decision point
    stage_retry: bool = False  # the student is back at a decision point after a wrong choice
    flag_causes: dict[str, str] = Field(default_factory=dict)  # flag -> harmful choice that first set it
    stage_slots: list[list[str]] = Field(default_factory=list)  # ideal "slots" (groups of equivalent ideal ids)
    stage_ideal_labels: list[str] = Field(default_factory=list)
    weak_topics: list[str] = Field(default_factory=list)
    narration: dict[str, Any] = Field(default_factory=dict)  # cached LLM scenario for current stage
    outcome_summary: str | None = None


# =========================================================================== API payloads
class OptionView(BaseModel):
    id: str
    label: str


class StageView(BaseModel):
    stage_id: str
    title: str
    kind: StageKind
    phase: str
    narrative: str
    hint: str | None = None
    prompt: str
    options: list[OptionView] = Field(default_factory=list)  # empty for `orders` (search instead)
    budget_total: int | None = None
    budget_left: int | None = None
    min_select: int = 1
    max_select: int | None = None
    justification_prompt: str | None = None
    llm_used: bool = False


class VitalsView(BaseModel):
    hr: int
    bp: str
    rr: int
    spo2: int
    temp: float
    rhythm: str
    trend: dict[str, Literal["up", "down", "steady"]]


class Answer(BaseModel):
    selected: list[str] = Field(default_factory=list)  # ids; for rank = ordered ids
    justification: str | None = None


# =========================================================================== LLM structured outputs
class ScenarioText(BaseModel):
    narrative: str = Field(description="Scenario text for the student, 60-160 words, second person.")
    hint: str = Field(default="", description="One-sentence Socratic hint (no answer given), or empty.")


class JustificationScore(BaseModel):
    score: int = Field(ge=0, le=2, description="0 = misses the key reasoning, 1 = partial, 2 = covers it")
    comment: str = Field(description="One or two sentences of feedback for the student")


class PlacementQuestion(BaseModel):
    stem: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str
    topic: str = ""
    difficulty: int = Field(default=2, ge=1, le=3)

    @model_validator(mode="after")
    def _distinct(self) -> "PlacementQuestion":
        if len({o.strip().lower() for o in self.options}) != 4:
            raise ValueError("options must be distinct")
        if len(self.stem.strip()) < 15:
            raise ValueError("stem too short")
        return self


class PlacementItem(BaseModel):
    """A question as stored server-side (with the answer key)."""

    q: PlacementQuestion
    lecture: str
    page: int
    chosen: int | None = None


class PlacementState(BaseModel):
    session_id: str
    items: list[PlacementItem] = Field(default_factory=list)
    target_difficulty: int = 2
    total: int = 10
    used_lectures: list[str] = Field(default_factory=list)
    plan: list[str] = Field(default_factory=list)
    finished: bool = False
    level: Level | None = None
    score: float | None = None
    weak_topics: list[str] = Field(default_factory=list)
