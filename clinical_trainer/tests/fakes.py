"""A fake LLM (pydantic-ai FunctionModel) so the whole app can be tested offline."""
from __future__ import annotations

import json
import re

from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel


def _all_text(messages) -> tuple[str, str]:
    instr, body = "", ""
    for m in messages:
        if isinstance(m, ModelRequest):
            instr += (getattr(m, "instructions", None) or "")
            for p in m.parts:
                body += str(getattr(p, "content", ""))
    return instr, body


class Behaviour:
    drop_numbers = False  # simulate an LLM that alters clinical numbers
    fail = False  # simulate a rate-limited / broken model
    calls: list[str] = []


def make_fake(behaviour: Behaviour | None = None) -> FunctionModel:
    b = behaviour or Behaviour()
    b.calls = []

    def fn(messages, info: AgentInfo) -> ModelResponse:
        instr, body = _all_text(messages)
        if b.fail:
            raise RuntimeError("429 rate limited")
        if "placement test" in instr:
            b.calls.append("placement")
            lec = re.search(r"LECTURE: (.+)", body).group(1).strip()
            diff = int(re.search(r"TARGET DIFFICULTY: (\d)", body).group(1))
            out = {
                "stem": f"A patient is being assessed in the {lec} clinic. Which statement is correct?",
                "options": ["Correct statement", "Wrong statement A", "Wrong statement B", "Wrong statement C"],
                "correct_index": 0,
                "explanation": f"Because the {lec} lecture says so.",
                "topic": lec,
                "difficulty": diff,
            }
        elif "narrator" in instr:
            b.calls.append("narrate")
            base = re.search(r"BASE SCENARIO \(facts you must keep\):\n(.*?)\n\nLECTURE EXCERPTS", body, re.S).group(1)
            if b.drop_numbers:
                base = re.sub(r"\d+", "some", base)
            pad = " Take a moment to think carefully about the most important next step before you act in this situation."
            out = {"narrative": base + pad, "hint": "Which lecture principle applies here?"}
        elif "grade a medical student" in instr:
            b.calls.append("justification")
            out = {"score": 2, "comment": "Good reasoning."}
        else:
            raise AssertionError("unknown agent: " + instr[:80])
        return ModelResponse(parts=[TextPart(json.dumps(out))])

    return FunctionModel(fn)
