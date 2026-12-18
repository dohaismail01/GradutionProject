"""Derive the knowledge graph from the reviewed Case 1 blueprint (until the supervisor's disease map arrives).

For each clinical context of the case (PCI centre STEMI, district STEMI, district STEMI with a recent stroke,
type A dissection presenting as STEMI) and each decision point, every option becomes a verdict edge to that
context: Ideal -> INDICATED_IN, Acceptable -> ACCEPTABLE_IN, Not useful -> NOT_USEFUL_IN, Harmful ->
CONTRAINDICATED_IN. Each edge keeps its lecture anchor and the authored feedback as evidence, so the graph can
be checked against the case (tests/test_knowledge.py replays every grade) and reviewed by Dr. Mohamed.
"""
from __future__ import annotations

import re

from .. import engine
from ..case_data import CASE1
from ..models import CaseSpec
from .graph import KnowledgeGraph, terms_of
from .schema import Edge, Node

PROVENANCE = "case1_blueprint"
EDGE_OF = {"ideal": "INDICATED_IN", "acceptable": "ACCEPTABLE_IN", "not_useful": "NOT_USEFUL_IN",
           "harmful": "CONTRAINDICATED_IN"}

# (context id, label, level, hidden_stroke, diseases present)
CONTEXTS = [
    ("ctx:stemi_pci", "Inferior STEMI, PCI-capable hospital", "easy", False, ["dis:stemi"]),
    ("ctx:stemi_district", "Inferior STEMI, district hospital (cath lab 3 h away)", "medium", False, ["dis:stemi"]),
    ("ctx:stemi_district_stroke", "Inferior STEMI, district hospital, ischaemic stroke 4 months ago", "medium", True,
     ["dis:stemi", "dis:stroke"]),
    ("ctx:dissection", "Type A aortic dissection presenting as inferior STEMI", "hard", False,
     ["dis:dissection", "dis:stemi"]),
]

DISEASES = [
    Node(id="dis:stemi", type="disease", name="STEMI",
         synonyms=["ST-elevation myocardial infarction", "ST elevation myocardial infarction", "acute myocardial infarction",
                   "inferior MI", "myocardial infarction"], props={"icd10": "I21.1"}),
    Node(id="dis:dissection", type="disease", name="aortic dissection", synonyms=["type A dissection", "dissecting aneurysm"],
         props={"icd10": "I71.0"}),
    Node(id="dis:stroke", type="disease", name="ischaemic stroke", synonyms=["ischemic stroke", "stroke"]),
    Node(id="cx:tamponade", type="complication", name="cardiac tamponade", synonyms=["tamponade", "Beck triad"]),
    Node(id="cx:ich", type="complication", name="intracranial haemorrhage", synonyms=["intracranial hemorrhage", "ICH"]),
    Node(id="cx:vf", type="complication", name="ventricular fibrillation", synonyms=["VF"]),
    Node(id="cx:papillary", type="complication", name="papillary muscle rupture", synonyms=["acute mitral regurgitation"]),
    Node(id="dis:hf", type="disease", name="heart failure", synonyms=["HFrEF", "reduced ejection fraction"]),
]

CLINICAL_EDGES = [
    ("dis:dissection", "dis:stemi", "MIMICS", "Aorta / IHD"),
    ("cx:tamponade", "dis:dissection", "COMPLICATES", "Pericardial / Aorta"),
    ("cx:vf", "dis:stemi", "COMPLICATES", "Arrhythmia / IHD"),
    ("cx:papillary", "dis:stemi", "COMPLICATES", "IHD / Valvular 1"),
    ("dis:hf", "dis:stemi", "COMPLICATES", "Heart failure"),
]


def _short_name(label: str) -> str:
    """'Aspirin 300 mg loading dose (4 x 75 mg ...)' -> 'Aspirin'; '12-lead ECG' stays."""
    base = re.split(r"\(|,|:| - ", label)[0]
    words = base.split()
    out = []
    for w in words:
        if re.fullmatch(r"\d+(\.\d+)?|mg|iu/kg|units?|x|mcg|ml", w.lower()) and out:
            break
        out.append(w)
        if len(out) == 4:
            break
    while out and out[-1].lower().strip(";.") in ("and", "or", "the", "a", "for", "to", "of", "now", "first"):
        out.pop()
    return " ".join(out).strip(" ;.")


def build_from_case(case: CaseSpec = CASE1) -> KnowledgeGraph:
    kg = KnowledgeGraph()
    kg.version = f"{case.id}-derived"
    for n in DISEASES:
        kg.add_node(n)
    for s, t, typ, lec in CLINICAL_EDGES:
        kg.add_edge(Edge(source=s, target=t, type=typ, props={"lecture": lec, "provenance": PROVENANCE}))
    for cid, label, _, _, diseases in CONTEXTS:
        kg.add_node(Node(id=cid, type="context", name=label))
        for d in diseases:
            kg.add_edge(Edge(source=cid, target=d, type="HAS_CONTEXT"))

    for cid, _, level, stroke, _ in CONTEXTS:
        state = engine.new_case(case, level, "teaching", hidden_stroke=stroke, session_id=f"kg-{cid}")
        for stage in case.stages.values():
            for o in stage.options:
                nid = f"{'inv' if stage.kind == 'orders' else 'act'}:{o.id}"
                if nid not in kg.g:
                    syn = [t for t in terms_of(o.keywords) if len(t) > 3]
                    kg.add_node(Node(id=nid, type="investigation" if stage.kind == "orders" else "action",
                                     name=_short_name(o.label), synonyms=syn,
                                     props={"label": o.label, "option_id": o.id, "needs_review": o.needs_review}))
                oc = engine.resolve_outcome(o, state)
                kg.add_edge(Edge(
                    source=nid, target=cid, type=EDGE_OF[oc.grade],
                    props={"stage": stage.id, "grade": oc.grade, "context": cid, "lecture": o.anchor,
                           "evidence": oc.feedback, "provenance": PROVENANCE,
                           "severity": "absolute" if oc.grade == "harmful" else None},
                ))
    return kg
