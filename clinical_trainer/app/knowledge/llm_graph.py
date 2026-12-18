"""Option C (Doha, 18 Dec): the knowledge graph is built automatically by an LLM from the lectures (GraphRAG).

Pipeline, run offline (python -m scripts.build_knowledge --llm), never while a student waits:
1. Every lecture chunk goes to the `graph` LLM job, which returns the entities and relations the chunk states.
   An answer is rejected (and retried once) if an entity name is not written in the chunk or a relation points
   outside its entity list, so every node and edge is grounded in a lecture page.
2. Entities are merged across chunks by normalised name and synonym (STEMI = ST-elevation myocardial infarction
   only if a chunk gives that synonym). Each node keeps the lectures and pages it came from; an edge keeps its
   support (how many chunks state it) and the chunk ids as evidence.
3. Each chunk gets MENTIONS edges to its entities, and communities are found with Louvain (GraphRAG uses Leiden),
   stored as `community` on each node, for community-level retrieval.
4. Results are cached per chunk (data/graph_extraction_cache.json), so an interrupted build resumes and a rebuild
   only pays for new or changed chunks.

What this graph is NOT used for: grading. Grades stay in the case engine. The graph only helps retrieval
(graph expansion) and gives the agent related concepts to cite. Nodes and edges carry provenance "llm" and
`reviewed: false`. As in the final architecture (section 7), only triples the expert approved (edge.reviewed_by
set) are used at run time (`approved_only`, KG_APPROVED_ONLY=1 by default); until then the app uses the Case 1
graph.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

import networkx as nx

from ..models import GraphExtraction
from .graph import KnowledgeGraph
from .schema import Edge, Node

log = logging.getLogger("clinical_trainer.knowledge")

TYPE_MAP = {"disease": "disease", "finding": "finding", "investigation": "investigation", "treatment": "action",
            "complication": "complication"}
REL_MAP = {"PRESENTS_WITH": "PRESENTS_WITH", "SHOWS": "SHOWS", "DIAGNOSED_BY": "DIAGNOSED_BY",
           "TREATED_BY": "TREATED_BY", "CONTRAINDICATED_IN": "CONTRAINDICATED_IN", "COMPLICATES": "COMPLICATES",
           "MIMICS": "MIMICS", "SUGGESTS": "SUGGESTS", "CAUSES": "CAUSES"}


def norm(name: str) -> str:
    n = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return re.sub(r"\s+", " ", n)


def node_id(name: str) -> str:
    return "ent:" + norm(name).replace(" ", "_")[:100]


def chunk_key(ch: dict[str, Any]) -> str:
    return hashlib.sha256(f"{ch['lecture']}|{ch['page']}|{ch['text']}".encode()).hexdigest()[:20]


def merge(extractions: Iterable[tuple[dict[str, Any], GraphExtraction]], version: str = "llm") -> KnowledgeGraph:
    """Merge per-chunk extractions into one graph (deterministic: same input, same graph)."""
    alias: dict[str, str] = {}  # normalised name or synonym -> node id
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}
    mentions: dict[str, set[str]] = defaultdict(set)
    chunks: dict[str, dict[str, Any]] = {}

    def resolve(name: str) -> str | None:
        return alias.get(norm(name))

    for ch, ex in extractions:
        chunks[ch["id"]] = ch
        local: dict[str, str] = {}
        for e in ex.entities:
            n = norm(e.name)
            if not n:
                continue
            nid = alias.get(n) or next((alias[norm(s)] for s in e.synonyms if norm(s) in alias), None) or node_id(e.name)
            d = nodes.setdefault(nid, {"name": e.name.strip(), "types": defaultdict(int), "synonyms": set(),
                                       "lectures": set(), "pages": set()})
            d["types"][TYPE_MAP[e.type]] += 1
            d["lectures"].add(ch["lecture"])
            d["pages"].add(f"{ch['lecture']} p.{ch['page']}")
            for s in [e.name, *e.synonyms]:
                if norm(s) and norm(s) != norm(d["name"]):
                    d["synonyms"].add(s.strip())
                alias.setdefault(norm(s), nid)
            local[n] = nid
            mentions[ch["id"]].add(nid)
        for r in ex.relations:
            a, b = local.get(norm(r.source)) or resolve(r.source), local.get(norm(r.target)) or resolve(r.target)
            if not a or not b or a == b:
                continue
            k = (a, b, REL_MAP[r.relation])
            ed = edges.setdefault(k, {"support": 0, "evidence": [], "lectures": set()})
            ed["support"] += 1
            if len(ed["evidence"]) < 5:
                ed["evidence"].append(ch["id"])
            ed["lectures"].add(ch["lecture"])

    kg = KnowledgeGraph()
    kg.version = version
    for nid, d in sorted(nodes.items()):
        typ = max(sorted(d["types"]), key=lambda t: d["types"][t])  # the type most chunks gave it
        lectures = sorted(d["lectures"])
        kg.add_node(Node(id=nid, type=typ, name=d["name"], synonyms=sorted(d["synonyms"]),
                         props={"lecture": lectures[0] if len(lectures) == 1 else None, "lectures": lectures,
                                "pages": sorted(d["pages"])[:20], "provenance": "llm", "reviewed": False}))
    for (a, b, t), ed in sorted(edges.items()):
        lec = sorted(ed["lectures"])
        kg.add_edge(Edge(source=a, target=b, type=t,  # type: ignore[arg-type]
                         props={"support": ed["support"], "evidence": ed["evidence"], "lecture": lec[0],
                                "lectures": lec, "provenance": "llm"}))
    for cid in sorted(mentions):
        ch = chunks[cid]
        kg.add_node(Node(id=f"chunk:{cid}", type="chunk", name=f"{ch['lecture']} p.{ch['page']}",
                         props={"lecture": ch["lecture"], "page": ch["page"]}))
        for nid in sorted(mentions[cid]):
            kg.add_edge(Edge(source=f"chunk:{cid}", target=nid, type="MENTIONS", props={"provenance": "llm", "lecture": ch["lecture"]}))
    add_communities(kg)
    return kg


def add_communities(kg: KnowledgeGraph, seed: int = 1) -> int:
    """Louvain communities over the concept graph (chunks left out), stored on each concept node."""
    g = nx.Graph()
    for u, v, d in kg.g.edges(data=True):
        if d.get("type") == "MENTIONS":
            continue
        w = g.get_edge_data(u, v, {}).get("weight", 0)
        g.add_edge(u, v, weight=w + d.get("props", {}).get("support", 1))
    if not g.number_of_nodes():
        return 0
    comms = nx.community.louvain_communities(g, weight="weight", seed=seed)
    for i, c in enumerate(sorted(comms, key=lambda c: (-len(c), sorted(c)[0]))):
        for n in c:
            kg.g.nodes[n].setdefault("props", {})["community"] = i
    return len(comms)


async def build_llm_graph(llm, chunks: list[dict[str, Any]], *, cache_path: Path | None = None,
                          concurrency: int = 4, limit: int | None = None) -> tuple[KnowledgeGraph, dict[str, int]]:
    """Run the extraction over the chunks (cached per chunk) and merge. Returns the graph and run stats."""
    cache: dict[str, Any] = {}
    if cache_path and cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    todo = chunks[:limit] if limit else chunks
    sem = asyncio.Semaphore(concurrency)
    stats = {"chunks": len(todo), "cached": 0, "extracted": 0, "failed": 0}

    async def one(ch):
        key = chunk_key(ch)
        if key in cache:
            stats["cached"] += 1
            return ch, GraphExtraction.model_validate(cache[key])
        async with sem:
            ex = await llm.extract_graph(lecture=ch["lecture"], page=ch["page"], text=ch["text"])
        if ex is None:
            stats["failed"] += 1
            return ch, None
        stats["extracted"] += 1
        cache[key] = ex.model_dump()
        return ch, ex

    results = await asyncio.gather(*(one(ch) for ch in todo))
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
    kg = merge([(ch, ex) for ch, ex in results if ex is not None])
    if stats["failed"]:
        log.warning("graph extraction failed for %d of %d chunks", stats["failed"], stats["chunks"])
    return kg, stats


def approved_only(kg: KnowledgeGraph) -> KnowledgeGraph:
    """Keep only expert-approved triples (edge.reviewed_by set), the concepts they touch and the chunk links to
    those concepts. Final architecture, section 7: 'only approved triples enter the graph tables'."""
    out = KnowledgeGraph()
    out.version = getattr(kg, "version", "llm")
    keep: set[str] = set()
    edges = []
    for u, v, d in kg.g.edges(data=True):
        if d["type"] != "MENTIONS" and d.get("reviewed_by"):
            keep |= {u, v}
            edges.append((u, v, d))
    for u, v, d in kg.g.edges(data=True):
        if d["type"] == "MENTIONS" and v in keep:
            keep.add(u)
            edges.append((u, v, d))
    for n in sorted(keep):
        out.add_node(Node(**{k: kg.g.nodes[n][k] for k in ("id", "type", "name", "synonyms", "props")
                             if k in kg.g.nodes[n]}))
    for u, v, d in edges:
        out.add_edge(Edge(source=u, target=v, type=d["type"], props=d.get("props", {}),
                          reviewed_by=d.get("reviewed_by")))
    return out


def lecture_subgraph(kg: KnowledgeGraph, lecture: str) -> KnowledgeGraph:
    """The per-lecture graph: concepts and images that came from `lecture`, and the edges between them that
    the lecture states. One unified graph is stored; a lecture's graph is this filter on lecture id."""
    out = KnowledgeGraph()
    out.version = getattr(kg, "version", "llm")
    keep = {n for n, d in kg.g.nodes(data=True)
            if lecture in (d.get("props", {}).get("lectures") or [d.get("props", {}).get("lecture")])}
    for n in sorted(keep):
        d = kg.g.nodes[n]
        out.add_node(Node(**{k: d[k] for k in ("id", "type", "name", "synonyms", "props") if k in d}))
    for u, v, d in kg.g.edges(data=True):
        p = d.get("props", {})
        if u in keep and v in keep and lecture in (p.get("lectures") or [p.get("lecture")]):
            out.add_edge(Edge(source=u, target=v, type=d["type"], props=p, reviewed_by=d.get("reviewed_by")))
    return out


def is_llm_graph(kg: KnowledgeGraph | None) -> bool:
    return bool(kg) and any(d.get("props", {}).get("provenance") == "llm" for d in kg.nodes())
