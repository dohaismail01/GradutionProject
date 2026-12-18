"""Knowledge graph and hybrid retrieval."""
import os

import pytest

from app import engine
from app.case_data import CASE1
from app.knowledge.case_graph import CONTEXTS, build_from_case
from app.knowledge.graph import KnowledgeGraph
from app.knowledge.schema import DiseaseMap, Edge, Node
from app.retrieval import HybridRetriever, fit_weights, mrr, ndcg_at, recall_at, rrf


@pytest.fixture(scope="module")
def kg():
    return build_from_case()


def test_graph_reproduces_every_grade_of_the_case(kg):
    """Regression oracle: the verdict edge of each option equals the engine's grade in each context."""
    n = 0
    for cid, _, level, stroke, _ in CONTEXTS:
        st = engine.new_case(CASE1, level, "teaching", hidden_stroke=stroke)
        for stage in CASE1.stages.values():
            for o in stage.options:
                nid = f"{'inv' if stage.kind == 'orders' else 'act'}:{o.id}"
                assert kg.verdict(nid, cid, stage.id) == engine.resolve_outcome(o, st).grade
                n += 1
    assert n > 300


def test_query_disease_map_explains_fibrinolysis_with_stroke(kg):
    rel = kg.relations(["act:lysis"], context="ctx:stemi_district_stroke")
    r = next(x for x in rel if x["stage"] == "reperf")
    assert r["relation"] == "CONTRAINDICATED_IN" and r["lecture"] == "IHD" and "stroke" in r["evidence"].lower()
    ok = next(x for x in kg.relations(["act:lysis"], context="ctx:stemi_district") if x["stage"] == "reperf")
    assert ok["relation"] == "INDICATED_IN"


def test_graph_json_round_trip_and_disease_map_validation(kg, tmp_path):
    kg.save_json(tmp_path / "g.json")
    again = KnowledgeGraph.load_json(tmp_path / "g.json")
    assert again.stats()["edges"] == kg.stats()["edges"]
    with pytest.raises(ValueError):
        DiseaseMap(version="x", nodes=[Node(id="a", type="disease", name="A")],
                   edges=[Edge(source="a", target="missing", type="MIMICS")])


def test_expand_and_ppr(kg):
    d = kg.expand(["dis:dissection"], hops=1)
    assert "cx:tamponade" in d and "dis:stemi" in d
    pr = kg.ppr(["dis:dissection"])
    assert pr["dis:dissection"] > pr.get("cx:papillary", 0)


def test_rrf_and_metrics():
    f = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert max(f, key=f.get) in ("a", "b") and f["d"] < f["a"]
    assert recall_at(["x", "a"], {"a"}) == 1.0 and mrr(["x", "a"], {"a"}) == 0.5
    assert ndcg_at(["a"], {"a"}) == 1.0


def test_hybrid_retriever_modes(kb, kg):
    r = HybridRetriever(kb, kg)
    assert kg.edges("MENTIONS")
    for mode in ("dense", "bm25", "rrf", "graph", "weighted"):
        hits = r.search("Beck triad hypotension distended neck veins muffled heart sounds", 3, mode=mode)
        assert hits and hits[0]["lecture"] in ("Pericardial", "Aorta") or mode == "dense"
    hits = r.search("absolute contraindications to fibrinolytic therapy", 3, lecture="IHD")
    assert all(h["lecture"] == "IHD" for h in hits)


def test_fit_weights_never_negative(kb, kg):
    r = HybridRetriever(kb, kg)
    feats = r.features("fibrinolysis contraindication stroke", seeds=["act:lysis"], lecture_hint=["IHD"])
    rel = {c for c in feats if r.chunks[c]["lecture"] == "IHD"}
    w = fit_weights([(feats, rel)])
    assert all(v >= 0 for v in w.w.values())


@pytest.mark.skipif(not os.getenv("PG_TEST_URL"), reason="set PG_TEST_URL to a PostgreSQL with pgvector")
def test_pgvector_store(kg):
    from app.pg_store import PgVectorKnowledgeBase, load_graph, save_graph
    from app.rag import HashEmbedding

    pg = PgVectorKnowledgeBase(os.environ["PG_TEST_URL"], HashEmbedding())
    pg.ingest()
    assert len(pg.lectures()) == 12
    assert pg.search("absolute contraindications to fibrinolytic therapy", 2, lecture="IHD")[0]["lecture"] == "IHD"
    save_graph(pg.engine, kg)
    assert load_graph(pg.engine).stats()["edges"]["CONTRAINDICATED_IN"] == kg.stats()["edges"]["CONTRAINDICATED_IN"]
