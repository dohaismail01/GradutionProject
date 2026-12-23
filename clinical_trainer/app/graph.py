"""The clinical progression loop as a pydantic-graph (mirrors the 'Clinical Case Agent' diagram).

Input  : current clinical state + the student's selected answer
Nodes  : retrieve -> determine_path_and_update_state -> (case complete?) -> generate / finalize
Output : the next scenario + MCQ (StageView) or the final review, then the graph ends and the
         system waits for the student's next answer (the API call is the 'wait' node).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel
from pydantic_graph import GraphBuilder, StepContext

from . import engine
from .llm import LLM
from .models import Answer, CaseSpec, CaseState, Move, OptionView, StageView
from .rag import KnowledgeBase, format_context


# --------------------------------------------------------------------------- deps / run state
@dataclass
class Deps:
    case: CaseSpec
    kb: KnowledgeBase
    llm: LLM
    retriever: Any = None  # HybridRetriever (BM25 + dense + RRF + graph); None = plain vector search
    kg: Any = None  # KnowledgeGraph

    def search(self, query: str, k: int = 4, lecture: str | None = None) -> list[dict]:
        if self.retriever is not None:
            from .config import settings

            return self.retriever.search(query, k=k, lecture=lecture, mode=settings.retrieval_mode)
        return self.kb.search(query, k=k, lecture=lecture)


@dataclass
class RunState:
    cs: CaseState
    answer: Answer
    context: str = ""
    move: Move | None = None
    next_stage: str | None = None


class TurnOutput(BaseModel):
    move: Move | None = None
    stage: StageView | None = None
    complete: bool = False
    review: dict[str, Any] | None = None


# --------------------------------------------------------------------------- helpers
def _lecture_of(anchor: str, lectures: list[str]) -> str | None:
    """Anchors look like 'IHD', 'Aorta / IHD', 'Heart failure / Valvular 1'. Return a known lecture name."""
    for part in (p.strip() for p in anchor.split("/")):
        for name in lectures:
            if name.lower() == part.lower():
                return name
    return None


def add_citations(deps: Deps, move: Move, limit: int = 1) -> None:
    lectures = deps.kb.lectures()
    for it in move.items:
        lec = _lecture_of(it.anchor, lectures)
        if lec is None:
            continue
        hits = deps.search(f"{it.label} {move.stage_title}", k=limit, lecture=lec)
        it.citations = [f"{h['lecture']} lecture, p.{h['page']}" for h in hits]
    # A step the student did or missed is already cited above. Only look up the ones a wrong choice replaced.
    cited = {it.label for it in move.items if it.grade == "ideal"}
    for r in move.ideal_reasons:
        lec = _lecture_of(r.anchor, lectures)
        if lec is None or r.label in cited or cited & set(r.label.split(" or ")):
            continue
        hits = deps.search(f"{r.label} {move.stage_title}", k=limit, lecture=lec)
        r.citations = [f"{h['lecture']} lecture, p.{h['page']}" for h in hits]


def option_views(state: CaseState, case: CaseSpec) -> list[OptionView]:
    stage = case.stages[state.stage_id]
    if stage.kind in ("orders", "info"):
        return []
    opts = [OptionView(id=o.id, label=o.label) for o in engine.available_options(stage, state)]
    random.Random(f"{state.session_id}:{stage.id}").shuffle(opts)  # never show the ideal order
    return opts


def build_view(state: CaseState, case: CaseSpec) -> StageView:
    stage = case.stages[state.stage_id]
    nar = state.narration if state.narration.get("stage_id") == stage.id else {}
    return StageView(
        stage_id=stage.id,
        title=stage.title,
        kind=stage.kind,
        phase=stage.phase,
        narrative=nar.get("narrative") or engine.stage_text(stage, state),
        hint=(nar.get("hint") or None) if state.mode == "teaching" else None,
        prompt=stage.prompt,
        options=option_views(state, case),
        budget_total=stage.budget,
        budget_left=engine.budget_left(state, case),
        min_select=stage.min_select,
        max_select=stage.max_select,
        justification_prompt=stage.justification.prompt if stage.justification else None,
        llm_used=bool(nar.get("llm_used")),
    )


async def present(deps: Deps, state: CaseState) -> StageView:
    """Generate (once) the personalised narration for the current stage and return the view."""
    stage = deps.case.stages[state.stage_id]
    if state.narration.get("stage_id") != stage.id:
        base = engine.stage_text(stage, state)
        hits = deps.search(f"{stage.title}. {stage.prompt}. {base}", k=3)
        recent = [f"{m.stage_title}: " + ", ".join(i.label for i in m.items if i.kind == 'chosen')[:160] for m in state.history[-3:]]
        res = await deps.llm.narrate(
            base, level=state.level, stage_title=stage.title, context=format_context(hits, 1800),
            recent=recent, weak_topics=state.weak_topics,
        )
        state.narration = {
            "stage_id": stage.id,
            "narrative": res.narrative if res else base,
            "hint": res.hint if res else "",
            "llm_used": bool(res),
        }
    return build_view(state, deps.case)


# --------------------------------------------------------------------------- graph
g = GraphBuilder(state_type=RunState, deps_type=Deps, input_type=RunState, output_type=TurnOutput)


@g.step
async def retrieve(ctx: StepContext[RunState, Deps, RunState]) -> RunState:
    """Retrieve lecture content relevant to the current clinical state and the student's answer."""
    rs = ctx.inputs
    d = ctx.deps
    stage = d.case.stages[rs.cs.stage_id]
    labels = {o.id: o.label for o in stage.options}
    chosen = [labels.get(s, s) for s in rs.answer.selected] or [labels.get(s, s) for s in rs.cs.stage_orders]
    hits = d.search(f"{stage.title}. {' ; '.join(chosen)}", k=3)
    rs.context = format_context(hits, 1500)
    return rs


@g.step
async def determine_path_and_update_state(ctx: StepContext[RunState, Deps, RunState]) -> RunState:
    """Grade the answer, determine the next clinical path, update the clinical state (clock, vitals,
    flags, score) and check the completion condition."""
    rs = ctx.inputs
    d = ctx.deps
    stage = d.case.stages[rs.cs.stage_id]
    move, nxt = engine.finish_stage(rs.cs, d.case, rs.answer)
    add_citations(d, move)
    if stage.justification:
        rs.cs.just_max += 2
        text = (rs.answer.justification or "").strip()
        if text:
            rubric = next((t.text for t in stage.justification.rubric if engine.cond_match(t.when, _state_at(rs.cs, move))), stage.justification.rubric[-1].text)
            res = await d.llm.score_justification(prompt_text=stage.justification.prompt, student_text=text, rubric=rubric)
            if res:
                move.justification_score, move.justification_comment = res.score, res.comment
                rs.cs.just_score += res.score
            else:
                move.justification_comment = "Not scored (AI unavailable); your answer is kept for the final review."
    rs.move, rs.next_stage = move, nxt
    return rs


def _state_at(cs: CaseState, move: Move) -> CaseState:
    return cs  # flags used by rubric conditions (variant/setting/hidden_stroke) do not change within a case


@g.step
async def generate(ctx: StepContext[RunState, Deps, RunState]) -> TurnOutput:
    """Generate the next clinical scenario + MCQ for the student."""
    rs = ctx.inputs
    view = await present(ctx.deps, rs.cs)
    return TurnOutput(move=rs.move, stage=view, complete=False)


@g.step
async def finalize(ctx: StepContext[RunState, Deps, RunState]) -> TurnOutput:
    """Case completed: final score and move-by-move review beside the ideal path."""
    rs = ctx.inputs
    return TurnOutput(move=rs.move, stage=None, complete=True, review=engine.final_review(rs.cs))


g.add(
    g.edge_from(g.start_node).to(retrieve),
    g.edge_from(retrieve).to(determine_path_and_update_state),
    g.edge_from(determine_path_and_update_state).to(
        g.decision()
        .branch(g.match(RunState, matches=lambda r: r.cs.status == "complete").to(finalize))
        .branch(g.match(RunState).to(generate))
    ),
    g.edge_from(generate).to(g.end_node),
    g.edge_from(finalize).to(g.end_node),
)
progression_graph = g.build()


async def advance(deps: Deps, cs: CaseState, answer: Answer) -> TurnOutput:
    """One turn of the loop: student answer in -> next scenario + MCQ (or final review) out."""
    rs = RunState(cs=cs, answer=answer)
    return await progression_graph.run(state=rs, deps=deps, inputs=rs)
