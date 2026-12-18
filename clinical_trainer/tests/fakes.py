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
    invent_entity = False  # simulate a graph extraction that names something the excerpt never says
    calls: list[str] = []


FAKE_TERMS = [  # what the fake graph extractor "recognises" in an excerpt (name, entity type)
    ("myocardial infarction", "disease"), ("stemi", "disease"), ("aortic dissection", "disease"),
    ("pericarditis", "disease"), ("cardiac tamponade", "complication"), ("pericardial effusion", "finding"),
    ("chest pain", "finding"), ("st elevation", "finding"), ("troponin", "investigation"), ("ecg", "investigation"),
    ("echocardiography", "investigation"), ("aspirin", "treatment"), ("heparin", "treatment"),
    ("primary pci", "treatment"), ("fibrinolysis", "treatment"), ("pericardiocentesis", "treatment"),
]
REL_FOR = {"finding": "PRESENTS_WITH", "investigation": "DIAGNOSED_BY", "treatment": "TREATED_BY",
           "complication": "COMPLICATES"}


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
        elif "extract a medical knowledge graph" in instr:
            b.calls.append("graph")
            text = body.split("EXCERPT:", 1)[1].lower()
            found = [(n, t) for n, t in FAKE_TERMS if re.search(r"\b" + re.escape(n) + r"\b", text)]
            ents = [{"name": n, "type": t, "synonyms": []} for n, t in found]
            if b.invent_entity:
                ents.append({"name": "Takotsubo cardiomyopathy", "type": "disease", "synonyms": []})
            dis = [n for n, t in found if t == "disease"]
            rels = [({"source": n, "relation": "COMPLICATES", "target": dis[0]} if t == "complication" else
                     {"source": dis[0], "relation": REL_FOR[t], "target": n})
                    for n, t in found if dis and t in REL_FOR and n != dis[0]]
            out = {"entities": ents, "relations": rels}
        else:
            raise AssertionError("unknown agent: " + instr[:80])
        return ModelResponse(parts=[TextPart(json.dumps(out))])

    return FunctionModel(fn)
