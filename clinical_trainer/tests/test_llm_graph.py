"""Option C: the knowledge graph is built by an LLM from the lecture chunks (GraphRAG)."""
from __future__ import annotations

import asyncio

import pytest

from app.knowledge import loader
from app.config import settings
from app.knowledge.graph import KnowledgeGraph
from app.knowledge.llm_graph import build_llm_graph, is_llm_graph, merge
from app.llm import LLM, check_extraction
from app.models import ExtractedEntity, ExtractedRelation, GraphExtraction
from tests.fakes import Behaviour, make_fake


def fake_llm(b: Behaviour | None = None) -> LLM:
    return LLM(make_fake(b), output_mode="prompted")


def ex(ents, rels=()):
    return GraphExtraction(entities=[ExtractedEntity(name=n, type=t, synonyms=s) for n, t, s in ents],
                           relations=[ExtractedRelation(source=a, relation=r, target=c) for a, r, c in rels])


TEXT1 = "STEMI (ST-elevation myocardial infarction) presents with chest pain. Treat with primary PCI."
TEXT2 = "In ST-elevation myocardial infarction, chest pain lasts over 20 minutes; aspirin is given."
CH1 = {"id": "IHD-p3-0", "lecture": "IHD", "page": 3, "text": TEXT1}
CH2 = {"id": "IHD-p4-0", "lecture": "IHD", "page": 4, "text": TEXT2}


def test_check_extraction_keeps_the_graph_grounded_in_the_excerpt():
    ok = ex([("STEMI", "disease", []), ("chest pain", "finding", [])], [("STEMI", "PRESENTS_WITH", "chest pain")])
    assert check_extraction(ok, TEXT1) is None
    made_up = ex([("Takotsubo cardiomyopathy", "disease", [])])
    assert "not written" in check_extraction(made_up, TEXT1)
    dangling = ex([("STEMI", "disease", [])], [("STEMI", "TREATED_BY", "primary PCI")])
    assert "not in the entity list" in check_extraction(dangling, TEXT1)


def test_merge_joins_synonyms_counts_support_and_keeps_provenance():
    kg = merge([
        (CH1, ex([("STEMI", "disease", ["ST-elevation myocardial infarction"]), ("chest pain", "finding", []),
                  ("primary PCI", "treatment", [])],
                 [("STEMI", "PRESENTS_WITH", "chest pain"), ("STEMI", "TREATED_BY", "primary PCI")])),
        (CH2, ex([("ST-elevation myocardial infarction", "disease", []), ("Chest pain", "finding", []),
                  ("aspirin", "treatment", [])],
                 [("ST-elevation myocardial infarction", "PRESENTS_WITH", "Chest pain"),
                  ("ST-elevation myocardial infarction", "TREATED_BY", "aspirin")])),
    ])
    stemi = kg.g.nodes["ent:stemi"]
    assert stemi["type"] == "disease" and "ST-elevation myocardial infarction" in stemi["synonyms"]
    assert stemi["props"]["provenance"] == "llm" and stemi["props"]["reviewed"] is False
    assert sorted(stemi["props"]["pages"]) == ["IHD p.3", "IHD p.4"]
    assert kg.g.nodes["ent:primary_pci"]["type"] == "action"  # treatment -> the graph's action type
    pres = [d for u, v, d in kg.g.edges(data=True) if d["type"] == "PRESENTS_WITH"]
    assert len(pres) == 1 and pres[0]["props"]["support"] == 2
    assert pres[0]["props"]["evidence"] == ["IHD-p3-0", "IHD-p4-0"]
    assert kg.g.has_edge("chunk:IHD-p4-0", "ent:stemi")  # MENTIONS
    assert all("community" in kg.g.nodes[n]["props"] for n in ("ent:stemi", "ent:aspirin"))
    assert is_llm_graph(kg)
    kg.to_map()  # every node and edge type validates


def test_build_from_lecture_chunks_with_cache(kb, tmp_path):
    chunks = [c for c in kb.all_chunks() if c["lecture"] in ("IHD", "Pericardial")][:12]
    cache = tmp_path / "cache.json"
    b = Behaviour()
    kg, stats = asyncio.run(build_llm_graph(fake_llm(b), chunks, cache_path=cache))
    assert stats["extracted"] + stats["failed"] == len(chunks) and stats["extracted"] > 0
    assert kg.g.number_of_nodes() > 0 and is_llm_graph(kg)
    b2 = Behaviour()
    kg2, stats2 = asyncio.run(build_llm_graph(fake_llm(b2), chunks, cache_path=cache))
    assert stats2["cached"] == stats["extracted"]
    assert b2.calls.count("graph") <= 2 * stats["failed"]  # only chunks that failed before are asked again
    assert sorted(kg2.g.nodes) == sorted(kg.g.nodes)


def test_an_extraction_naming_something_not_in_the_text_is_dropped():
    b = Behaviour()
    b.invent_entity = True
    kg, stats = asyncio.run(build_llm_graph(fake_llm(b), [CH1]))
    assert stats["failed"] == 1 and b.calls.count("graph") == 2  # rejected, retried once, then left out
    assert not any(n.startswith("ent:") for n in kg.g.nodes)


@pytest.fixture
def graph_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "knowledge_graph_llm", tmp_path / "kg_llm.json")
    monkeypatch.setattr(settings, "knowledge_graph", tmp_path / "kg_case.json")
    monkeypatch.setattr(settings, "knowledge_graph_source", "llm")
    return tmp_path


def test_retrieval_uses_the_llm_graph_once_built_else_the_case_graph(kb, graph_paths):
    kg, _ = loader.build_retrieval(kb)
    assert not is_llm_graph(kg) and kg.g.has_node("cx:tamponade")  # not built yet: case-derived fallback
    built = merge([(CH1, ex([("STEMI", "disease", []), ("chest pain", "finding", []), ("primary PCI", "treatment", [])],
                            [("STEMI", "PRESENTS_WITH", "chest pain"), ("STEMI", "TREATED_BY", "primary PCI")]))])
    built.save_json(settings.knowledge_graph_llm)
    kg, _ = loader.build_retrieval(kb)
    assert not is_llm_graph(kg)  # built but nothing approved by the expert yet: still the case graph
    for u, v, k, d in built.g.edges(keys=True, data=True):  # the expert approves one triple
        if d["type"] == "PRESENTS_WITH":
            built.g.edges[u, v, k]["reviewed_by"] = "Dr. Mohamed"
    built.save_json(settings.knowledge_graph_llm)
    kg, retriever = loader.build_retrieval(kb)
    assert is_llm_graph(kg) and kg.g.has_node("ent:chest_pain") and retriever is not None
    assert not kg.g.has_node("ent:primary_pci")  # unapproved triple left out


def test_case_images_link_into_the_llm_graph_by_name():
    from app import lecture_images as li

    text = ("Echocardiography shows a pericardial effusion; right ventricular diastolic collapse suggests cardiac "
            "tamponade. CT angiography shows an intimal flap in aortic dissection.")
    kg = merge([({"id": "x-p1-0", "lecture": "Pericardial", "page": 1, "text": text}, ex([
        ("Echocardiography", "investigation", []), ("pericardial effusion", "finding", []),
        ("cardiac tamponade", "complication", []), ("CT angiography", "investigation", []),
        ("intimal flap", "finding", []), ("aortic dissection", "disease", [])]))])
    img = li.LectureImage(id="abc", sha256="abc", lecture="Pericardial", page=13, index=0, bbox=[], file_path="x.png",
                          width=400, height=300, modality="echo", view=None, caption=None, findings="UNVERIFIED",
                          shows=["fnd:pericardial_effusion"], investigation="inv:echo", case_use={"case": "case1"})
    li.add_to_graph(kg, [img])
    out = {(d["type"], v) for _, v, d in kg.g.out_edges("img:abc", data=True)}
    assert ("IS_A", "ent:echocardiography") in out and ("SHOWS", "ent:pericardial_effusion") in out
    assert li.images_for(kg, "cx:tamponade", "echo") == ["abc"]
    kg.to_map()


def test_lecture_subgraph_keeps_only_that_lecture():
    from app.knowledge.llm_graph import lecture_subgraph

    peri = {"id": "Peri-p2-0", "lecture": "Pericardial", "page": 2,
            "text": "Pericarditis presents with chest pain; pericardial effusion may follow."}
    kg = merge([(CH1, ex([("STEMI", "disease", []), ("chest pain", "finding", [])], [("STEMI", "PRESENTS_WITH", "chest pain")])),
                (peri, ex([("Pericarditis", "disease", []), ("chest pain", "finding", [])],
                          [("Pericarditis", "PRESENTS_WITH", "chest pain")]))])
    sub = lecture_subgraph(kg, "Pericardial")
    assert sub.g.has_node("ent:pericarditis") and sub.g.has_node("ent:chest_pain")  # shared concept appears in both
    assert not sub.g.has_node("ent:stemi")
    rels = {(u, v) for u, v, d in sub.g.edges(data=True) if d["type"] == "PRESENTS_WITH"}
    assert rels == {("ent:pericarditis", "ent:chest_pain")}


def test_expert_review_csv_round_trip(kb, graph_paths, tmp_path):
    from scripts.review_triples import export, import_
    import csv

    merge([(CH1, ex([("STEMI", "disease", []), ("chest pain", "finding", []), ("primary PCI", "treatment", [])],
                    [("STEMI", "PRESENTS_WITH", "chest pain"), ("STEMI", "TREATED_BY", "primary PCI")]))]
          ).save_json(settings.knowledge_graph_llm)
    path = tmp_path / "review.csv"
    assert export(path, "IHD") == 2
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    for r in rows:
        r["decision"] = "approve" if r["relation"] == "TREATED_BY" else "reject"
        r["weight"] = "ideal action" if r["relation"] == "TREATED_BY" else ""
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    assert import_(path, "Dr. Mohamed") == {"approved": 1, "rejected": 1, "unchanged": 0}
    kg, _ = loader.build_retrieval(kb)
    edges = [d for _, _, d in kg.g.edges(data=True) if d["type"] != "MENTIONS"]
    assert [(d["type"], d["reviewed_by"], d["props"]["weight"]) for d in edges] == [("TREATED_BY", "Dr. Mohamed", "ideal action")]
