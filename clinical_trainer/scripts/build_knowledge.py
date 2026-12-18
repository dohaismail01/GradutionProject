"""Build the knowledge graph and store it.

    python -m scripts.build_knowledge --llm                # option C: LLM extracts the graph from every lecture chunk
                                                           #   -> data/knowledge_graph_llm.json (needs an LLM key)
    python -m scripts.build_knowledge --llm --limit 20     # try it on the first 20 chunks
    python -m scripts.build_knowledge --llm --fake         # dry run with the offline fake model (no key)
    python -m scripts.build_knowledge                      # fallback: derive from Case 1 -> data/knowledge_graph.json
    python -m scripts.build_knowledge --map disease_map.json   # load a supervisor's disease map instead
    python -m scripts.build_knowledge --db                 # also write kg_nodes / kg_edges (DATABASE_URL)

The LLM build caches each chunk's answer in data/graph_extraction_cache.json, so a rerun only pays for new or
changed chunks. Grades never come from this graph.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.config import settings
from app.knowledge.case_graph import build_from_case
from app.knowledge.graph import KnowledgeGraph

CACHE = Path(settings.knowledge_graph_llm).with_name("graph_extraction_cache.json")


def _kb():
    """The same lecture store the app uses (pgvector on PostgreSQL, else ChromaDB), so chunk ids match."""
    from app.backend.config import backend_settings
    from app.pg_store import make_knowledge_base
    from app.rag import make_embedder

    kb = make_knowledge_base(backend_settings.database_url, make_embedder("hash" if backend_settings.fake_llm else None))
    kb.ensure_ready()
    return kb


def build_llm(limit: int | None, concurrency: int, fake: bool = False) -> KnowledgeGraph:
    from app.knowledge.llm_graph import build_llm_graph
    from app.llm import LLM

    chunks = _kb().all_chunks()
    if fake:  # dry run of the whole pipeline with the offline fake model: no key, no cost, no cache
        from tests.fakes import make_fake

        llm, cache = LLM(make_fake(), output_mode="prompted"), None
    else:
        llm, cache = LLM(), CACHE
        if not llm.available:
            raise SystemExit("No LLM configured: set OPENROUTER_API_KEY (and FAKE_LLM=0) in .env")
    kg, stats = asyncio.run(build_llm_graph(llm, chunks, cache_path=cache, concurrency=concurrency, limit=limit))
    print("extraction:", stats)
    print("tokens:", llm.usage, "(chunks already in the cache cost nothing)")
    report(kg)
    return kg


def report(kg: KnowledgeGraph) -> None:
    """Triples per lecture and how many case images link into the graph."""
    from collections import Counter

    from app import lecture_images as li

    per = Counter()
    for _, _, d in kg.g.edges(data=True):
        if d["type"] != "MENTIONS":
            for lec in d.get("props", {}).get("lectures") or [d.get("props", {}).get("lecture")]:
                per[lec] += 1
    print("triples per lecture:", dict(sorted(per.items())))
    links = {cid: li.resolve_id(kg, cid) for cid in li.ID_NAMES}
    print("case-image links found by name:", {k: v for k, v in links.items() if v and not v.startswith("fnd:")})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="build the graph with the LLM from the lectures (option C)")
    ap.add_argument("--limit", type=int, help="only the first N chunks (with --llm)")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--fake", action="store_true", help="dry run with the fake model -> data/knowledge_graph_llm_fake.json")
    ap.add_argument("--map")
    ap.add_argument("--db", action="store_true")
    a = ap.parse_args()
    if a.llm:
        kg = build_llm(a.limit, a.concurrency, a.fake)
        out = settings.knowledge_graph_llm.with_name("knowledge_graph_llm_fake.json") if a.fake else settings.knowledge_graph_llm
    else:
        kg, out = (KnowledgeGraph.load_json(Path(a.map)) if a.map else build_from_case()), settings.knowledge_graph
    kg.save_json(out)
    print("graph:", kg.stats(), "->", out)
    if a.db:
        from sqlalchemy import create_engine

        from app.backend.config import backend_settings
        from app.pg_store import save_graph

        n = save_graph(create_engine(backend_settings.database_url), kg)
        print(f"wrote {n} nodes to kg_nodes / kg_edges")


if __name__ == "__main__":
    main()
