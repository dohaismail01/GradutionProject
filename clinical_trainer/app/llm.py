"""The AI agent layer (PydanticAI).

Three jobs, all through one model (free DeepSeek via OpenRouter by default):
  1. generate adaptive placement-test questions from retrieved lecture text,
  2. write the scenario narration for each stage, personalised to the student's level,
  3. score the short written justification against a rubric (lenient on meaning).

Grades and points are NEVER decided by the LLM (they come from the reviewed case blueprint).
Every call has a deterministic fallback so a rate-limited free model cannot break a session.
"""
from __future__ import annotations

import asyncio
import logging
import random
import re
from typing import Any

from pydantic_ai import Agent, ModelRetry, PromptedOutput

from .config import settings
from .models import GraphExtraction, JustificationScore, PlacementQuestion, ScenarioText

log = logging.getLogger("clinical_trainer.llm")

GRAPH_INSTRUCTIONS = """You extract a medical knowledge graph from ONE cardiology lecture excerpt.
Return the clinical entities the excerpt names and the relations it states between them.
Rules:
- Use ONLY what the excerpt says. Every entity name must be copied from the excerpt (same words; you may change case).
- Entity types: disease, finding (symptom, sign, ECG or imaging finding, lab result), investigation, treatment (drug, procedure), complication.
- Relations: PRESENTS_WITH (disease -> finding), SHOWS (investigation -> finding), DIAGNOSED_BY (disease -> investigation),
  TREATED_BY (disease -> treatment), CONTRAINDICATED_IN (treatment -> disease or finding), COMPLICATES (complication -> disease),
  MIMICS (disease -> disease), SUGGESTS (finding -> disease), CAUSES (disease or treatment -> complication or finding).
- Only relations the excerpt states. Both ends must be entities in your list. No doses or numbers as entities.
- At most 25 entities and 30 relations. An excerpt with no clinical content returns empty lists.
"""

SCENARIO_INSTRUCTIONS = """You are the narrator of a clinical simulation for medical students (cardiology).
Rewrite the BASE SCENARIO for the student.
Rules:
- Keep every clinical fact, number, unit and time from the base scenario exactly as given. Do not add findings, tests, drugs or numbers.
- Do not name or hint at which answer option is best. Never mention grades, points, or the 'ideal' answer.
- Second person ("you"), present tense, 60-160 words.
- Adapt tone to the student level: easy = plain words and a clear cue; medium = standard; hard = terse and realistic.
- `hint`: at most ONE Socratic question that points the student to a relevant concept in the LECTURE EXCERPTS (never the answer). Empty string if none fits.
Answer only with the requested JSON."""

JUSTIFICATION_INSTRUCTIONS = """You grade a medical student's short written justification (2-3 lines) against a rubric.
Be lenient: judge MEANING, accept synonyms, abbreviations and imperfect English. Do not penalise style or length.
Score: 2 = covers the key reasoning in the rubric; 1 = covers part of it; 0 = misses it or is irrelevant.
`comment`: 1-2 sentences to the student saying what was good and what was missing. Do not reveal grades of other options.
Answer only with the requested JSON."""

PLACEMENT_INSTRUCTIONS = """You write ONE multiple-choice question for a cardiology placement test, using ONLY the lecture excerpt provided.
Rules:
- Exactly 4 distinct options, exactly one correct. Plausible distractors from the same topic. No 'all of the above' / 'none of the above'.
- Prefer a short clinical vignette; do not mention 'the text', 'the excerpt' or 'the lecture' in the question.
- The correct option must not be recognisable by length or wording alone.
- Match the requested difficulty: 1 = recall of a fact, 2 = application to a simple case, 3 = multi-step reasoning or a subtle distinction.
- `explanation`: 1-3 sentences explaining why the correct option is right, grounded in the excerpt.
- `topic`: 2-4 word topic label.
- `difficulty`: the difficulty you actually wrote (1-3).
Answer only with the requested JSON."""


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,/]\d+)?", text))


def build_model():
    """Return a pydantic-ai model (primary + free fallback) or None when no API key is set."""
    if not settings.openrouter_api_key:
        return None
    from pydantic_ai.models.fallback import FallbackModel
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openrouter import OpenRouterProvider

    provider = OpenRouterProvider(api_key=settings.openrouter_api_key)
    primary = OpenAIChatModel(settings.model_id, provider=provider)
    if settings.fallback_model_id and settings.fallback_model_id != settings.model_id:
        return FallbackModel(primary, OpenAIChatModel(settings.fallback_model_id, provider=provider))
    return primary


class LLMUnavailable(RuntimeError):
    pass


def describe_error(e: BaseException | None) -> str:
    """Readable text for an error, unpacking grouped errors (FallbackModel) into their real causes."""
    if e is None:
        return "unknown error"
    subs = getattr(e, "exceptions", None)
    if subs:
        return " | ".join(describe_error(x) for x in subs)
    body = getattr(e, "body", None)
    status = getattr(e, "status_code", "")
    return f"{type(e).__name__} {status}: {e} {body or ''}".strip()


class LLM:
    def __init__(self, model: Any = None, *, output_mode: str | None = None, timeout_s: float | None = None):
        self.model = model if model is not None else build_model()
        self.timeout_s = timeout_s or settings.llm_timeout_s
        mode = output_mode or settings.output_mode

        def out(t):
            return PromptedOutput(t) if mode == "prompted" else t

        self._scenario = self._justification = self._placement = self._graph = None
        self.usage: dict[str, dict[str, int]] = {}  # tokens per model, for cost reports of offline jobs
        if self.model is not None:
            self._scenario = Agent(self.model, output_type=out(ScenarioText), instructions=SCENARIO_INSTRUCTIONS, retries=2)
            self._justification = Agent(
                self.model, output_type=out(JustificationScore), instructions=JUSTIFICATION_INSTRUCTIONS, retries=2
            )
            self._placement = Agent(
                self.model, output_type=out(PlacementQuestion), instructions=PLACEMENT_INSTRUCTIONS, retries=2
            )
            self._graph = Agent(self.model, output_type=out(GraphExtraction), instructions=GRAPH_INSTRUCTIONS, retries=2)
            self._install_validators()

    @property
    def available(self) -> bool:
        return self.model is not None

    # ------------------------------------------------------------------ validators
    def _install_validators(self) -> None:
        @self._scenario.output_validator
        def _check_scenario(ctx, out: ScenarioText) -> ScenarioText:
            words = len(out.narrative.split())
            if words < 25 or words > 230:
                raise ModelRetry("The narrative must be 60-160 words.")
            low = (out.narrative + " " + out.hint).lower()
            if re.search(r"\b(ideal|harmful|not useful|points?|best option|correct answer)\b", low):
                raise ModelRetry("Do not mention grades, points or the best option.")
            return out

    # ------------------------------------------------------------------ helpers
    async def _run(self, agent: Agent, prompt: str):
        return await asyncio.wait_for(agent.run(prompt), timeout=self.timeout_s)

    def _count(self, r) -> Any:
        """Add one run's tokens to self.usage (per model). Usage is a report, never a reason to fail a call."""
        try:
            u = r.usage
            name = getattr(r.response, "model_name", None) or "model"
            t = self.usage.setdefault(name, {"requests": 0, "input_tokens": 0, "output_tokens": 0})
            t["requests"] += 1
            t["input_tokens"] += getattr(u, "input_tokens", 0) or 0
            t["output_tokens"] += getattr(u, "output_tokens", 0) or 0
        except Exception:
            pass
        return r.output

    # ------------------------------------------------------------------ scenario narration
    async def narrate(
        self, base: str, *, level: str, stage_title: str, context: str, recent: list[str], weak_topics: list[str]
    ) -> ScenarioText | None:
        """Personalised narration. Returns None (caller uses the base text) on any failure."""
        if not self._scenario:
            return None
        prompt = (
            f"STUDENT LEVEL: {level}\n"
            f"WEAK TOPICS (from placement test): {', '.join(weak_topics) or 'none'}\n"
            f"STAGE: {stage_title}\n"
            f"WHAT HAS HAPPENED SO FAR: {' | '.join(recent) or 'nothing yet'}\n\n"
            f"BASE SCENARIO (facts you must keep):\n{base}\n\n"
            f"LECTURE EXCERPTS (for the hint only):\n{context or '(none)'}"
        )
        needed = _numbers(base)
        try:
            for _ in range(2):
                res = (await self._run(self._scenario, prompt)).output
                if needed <= _numbers(res.narrative):
                    return res
                prompt += "\n\nYour previous answer dropped some numbers. Keep ALL numbers from the base scenario."
        except Exception as e:  # network, rate limit, validation... never break the session
            log.warning("narration failed, using base text: %s", e)
        return None

    # ------------------------------------------------------------------ justification
    async def score_justification(self, *, prompt_text: str, student_text: str, rubric: str) -> JustificationScore | None:
        if not self._justification or not student_text.strip():
            return None
        prompt = (
            f"QUESTION ASKED TO THE STUDENT: {prompt_text}\n"
            f"RUBRIC (key points a good answer contains): {rubric}\n"
            f"STUDENT ANSWER: {student_text.strip()[:1200]}"
        )
        try:
            return (await self._run(self._justification, prompt)).output
        except Exception as e:
            log.warning("justification scoring failed: %s", e)
            return None

    # ------------------------------------------------------------------ placement
    async def placement_question(
        self, *, excerpt: str, lecture: str, difficulty: int, rng: random.Random | None = None
    ) -> PlacementQuestion:
        if not self._placement:
            raise LLMUnavailable("No OPENROUTER_API_KEY configured: cannot generate placement questions.")
        rng = rng or random.Random()
        prompt = f"TARGET DIFFICULTY: {difficulty}\nLECTURE: {lecture}\nLECTURE EXCERPT:\n{excerpt}"
        last: Exception | None = None
        for _ in range(3):
            try:
                q = (await self._run(self._placement, prompt)).output
            except Exception as e:
                last = e
                continue
            # shuffle options so the key is not positionally biased
            order = list(range(4))
            rng.shuffle(order)
            correct_text = q.options[q.correct_index]
            opts = [q.options[i] for i in order]
            return q.model_copy(update={"options": opts, "correct_index": opts.index(correct_text), "difficulty": difficulty})
        raise LLMUnavailable(f"Could not generate a placement question: {describe_error(last)}")

    # ------------------------------------------------------------------ knowledge graph extraction (GraphRAG)
    async def extract_graph(self, *, lecture: str, page: int, text: str) -> GraphExtraction | None:
        """Entities and relations stated in one lecture chunk. Rejected (and retried once) when a name is not
        in the excerpt or a relation points outside the entity list, so the graph stays grounded in the text.
        Returns None when the model is unavailable or both answers are rejected."""
        if not self._graph:
            return None
        prompt = f"LECTURE: {lecture} (page {page})\n\nEXCERPT:\n{text}"
        for _ in range(2):
            try:
                r = await asyncio.wait_for(self._graph.run(prompt), timeout=settings.graph_timeout_s)
            except Exception as e:
                log.warning("graph extraction failed for %s p.%s: %s", lecture, page, describe_error(e))
                return None
            out = self._count(r)
            reason = check_extraction(out, text)
            if reason is None:
                return out
            prompt += f"\n\nYour previous answer was rejected: {reason}"
        log.warning("graph extraction rejected for %s p.%s: %s", lecture, page, reason)
        return None


def check_extraction(out: GraphExtraction, text: str) -> str | None:
    """Why an extraction is not grounded in `text`, or None when every name is written in the excerpt."""
    low = re.sub(r"\s+", " ", text.lower())
    names = set()
    for e in out.entities:
        n = e.name.strip().lower()
        if not n or n not in low:
            return f"entity '{e.name}' is not written in the excerpt"
        names.add(n)
    for r in out.relations:
        if r.source.strip().lower() not in names or r.target.strip().lower() not in names:
            return f"relation {r.source} -{r.relation}-> {r.target} uses a name that is not in the entity list"
    return None
