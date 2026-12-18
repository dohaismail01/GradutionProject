"""Load the knowledge graph and build the hybrid retriever the case uses (GraphRAG).

Graph source, in order:
  1. the LLM-built graph (data/knowledge_graph_llm.json), keeping only expert-approved triples
     when KG_APPROVED_ONLY=1 (final architecture, section 7);
  2. the saved case-derived graph (data/knowledge_graph.json);
  3. a graph derived from Case 1 now.
On PostgreSQL the graph is also kept in kg_nodes / kg_edges.
"""
from __future__ import annotations

import json
import logging

from ..config import settings
from .case_graph import build_from_case
from .graph import KnowledgeGraph
from .llm_graph import approved_only, is_llm_graph

log = logging.getLogger("clinical_trainer")

_CACHE: dict[int, tuple] = {}


def load_graph_file() -> KnowledgeGraph:
    if settings.knowledge_graph_source == "llm":
        if settings.knowledge_graph_llm.exists():
            kg = KnowledgeGraph.load_json(settings.knowledge_graph_llm)
            if not settings.kg_approved_only:
                return kg
            kg = approved_only(kg)
            if any(d["type"] != "MENTIONS" for _, _, d in kg.g.edges(data=True)):
                return kg
            log.warning("no expert-approved triples in %s yet; using the case-derived graph", settings.knowledge_graph_llm)
        else:
            log.warning("LLM knowledge graph not built yet (%s); using the case-derived graph. "
                        "Build it with: python -m scripts.build_knowledge --llm", settings.knowledge_graph_llm)
    if settings.knowledge_graph.exists():
        return KnowledgeGraph.load_json(settings.knowledge_graph)
    return build_from_case()


def build_retrieval(kb):
    """(knowledge graph, HybridRetriever) for this lecture store, or (None, None) when it cannot list chunks."""
    from ..retrieval import HybridRetriever, Weights

    if not hasattr(kb, "all_chunks"):
        return None, None
    kg = None
    engine = getattr(kb, "engine", None)  # PostgreSQL store: the graph lives in kg_nodes / kg_edges
    if engine is not None:
        from ..pg_store import load_graph, save_graph

        kg = load_graph(engine)
        # The stored graph is stale when an LLM graph has been built since the case graph was saved.
        if kg is not None and settings.knowledge_graph_source == "llm" and not is_llm_graph(kg) \
                and settings.knowledge_graph_llm.exists():
            kg = None
    if kg is None:
        kg = load_graph_file()
        if engine is not None:
            save_graph(engine, kg)
    weights = None
    if settings.retrieval_weights.exists():
        weights = Weights(json.loads(settings.retrieval_weights.read_text())["weights"])
    return kg, HybridRetriever(kb, kg, weights=weights)


def cached_retrieval(kb):
    """build_retrieval once per lecture store (the BM25 index and graph are read-only after start-up)."""
    hit = _CACHE.get(id(kb))
    if hit and hit[0] is kb:
        return hit[1:]
    out = build_retrieval(kb)
    _CACHE[id(kb)] = (kb, *out)
    return out
