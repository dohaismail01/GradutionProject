"""The knowledge graph in memory (NetworkX), with JSON and database persistence and the queries the
retrieval pipeline and the agent use."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

import networkx as nx

from .schema import DiseaseMap, Edge, Node

VERDICT_EDGES = ("INDICATED_IN", "ACCEPTABLE_IN", "NOT_USEFUL_IN", "CONTRAINDICATED_IN")
_STOP = set("the a an and of to in on for with is are or by as at it this that from be not no if any all".split())


def terms_of(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z][a-z0-9\-]+", text.lower()) if t not in _STOP and len(t) > 2]


class KnowledgeGraph:
    def __init__(self) -> None:
        self.g = nx.MultiDiGraph()
        self.version = ""

    # ------------------------------------------------------------------ building
    def add_node(self, n: Node) -> None:
        self.g.add_node(n.id, **n.model_dump())

    def add_edge(self, e: Edge) -> None:
        self.g.add_edge(e.source, e.target, key=f"{e.type}:{e.props.get('stage', '')}", **e.model_dump())

    def add_map(self, m: DiseaseMap) -> None:
        self.version = m.version
        for n in m.nodes:
            self.add_node(n)
        for e in m.edges:
            self.add_edge(e)

    def nodes(self, type_: str | None = None) -> list[dict[str, Any]]:
        return [d for _, d in self.g.nodes(data=True) if type_ is None or d.get("type") == type_]

    def edges(self, type_: str | None = None) -> list[dict[str, Any]]:
        return [d for _, _, d in self.g.edges(data=True) if type_ is None or d.get("type") == type_]

    # ------------------------------------------------------------------ persistence
    def to_map(self) -> DiseaseMap:
        return DiseaseMap(
            version=self.version,
            nodes=[Node.model_validate(d) for d in self.nodes()],
            edges=[Edge.model_validate(d) for d in self.edges()],
        )

    def save_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_map().model_dump_json(indent=1), encoding="utf-8")

    @classmethod
    def load_json(cls, path: Path) -> "KnowledgeGraph":
        kg = cls()
        kg.add_map(DiseaseMap.model_validate_json(path.read_text(encoding="utf-8")))
        return kg

    # ------------------------------------------------------------------ chunk links
    def link_chunks(self, chunks: Iterable[dict[str, Any]], min_hits: int = 1) -> int:
        """MENTIONS edges from each lecture chunk to every concept whose name or synonym it contains."""
        concepts = [d for d in self.nodes() if d["type"] not in ("chunk", "context")]
        patterns = []
        for c in concepts:
            phrases = [c["name"], *c.get("synonyms", [])]
            pats = [re.compile(r"\b" + re.escape(p.lower()) + r"\b") for p in phrases if len(p) >= 3]
            patterns.append((c["id"], pats))
        n = 0
        for ch in chunks:
            text = ch["text"].lower()
            hits = [cid for cid, pats in patterns if sum(1 for p in pats if p.search(text)) >= min_hits]
            if not hits:
                continue
            self.add_node(Node(id=f"chunk:{ch['id']}", type="chunk", name=f"{ch['lecture']} p.{ch['page']}",
                               props={"lecture": ch["lecture"], "page": ch["page"]}))
            for cid in hits:
                self.add_edge(Edge(source=f"chunk:{ch['id']}", target=cid, type="MENTIONS"))
                n += 1
        return n

    # ------------------------------------------------------------------ queries
    def find(self, text: str, types: tuple[str, ...] = ("disease", "finding", "investigation", "action",
                                                        "complication", "result")) -> list[str]:
        """Concept ids whose name or a synonym appears in `text`."""
        low = text.lower()
        out = []
        for d in self.nodes():
            if d["type"] not in types:
                continue
            for p in [d["name"], *d.get("synonyms", [])]:
                if len(p) >= 3 and re.search(r"\b" + re.escape(p.lower()) + r"\b", low):
                    out.append(d["id"])
                    break
        return out

    def relations(self, entity_ids: Iterable[str], context: str | None = None) -> list[dict[str, Any]]:
        """query_disease_map: verdict and clinical relations touching the given concepts (optionally one context)."""
        ids = set(entity_ids)
        out = []
        for u, v, d in self.g.edges(data=True):
            if d["type"] in ("MENTIONS", "HAS_CONTEXT"):
                continue
            if u not in ids and v not in ids:
                continue
            if context and d["type"] in VERDICT_EDGES and d["props"].get("context") != context:
                continue
            out.append({
                "subject": self.g.nodes[u].get("name", u), "subject_id": u, "relation": d["type"],
                "object": self.g.nodes[v].get("name", v), "object_id": v,
                **{k: d["props"].get(k) for k in ("stage", "grade", "severity", "lecture", "page", "evidence", "context")
                   if d["props"].get(k) is not None},
            })
        return out

    def expand(self, seeds: Iterable[str], hops: int = 2) -> dict[str, int]:
        """Concepts within `hops` of the seeds (ignoring chunks), with their distance."""
        und = self.g.to_undirected(as_view=True)
        dist: dict[str, int] = {}
        frontier = [s for s in seeds if s in self.g]
        for s in frontier:
            dist[s] = 0
        for h in range(1, hops + 1):
            nxt = []
            for u in frontier:
                for v in und.neighbors(u):
                    if v in dist or self.g.nodes[v].get("type") == "chunk":
                        continue
                    dist[v] = h
                    nxt.append(v)
            frontier = nxt
        return dist

    def ppr(self, seeds: Iterable[str], alpha: float = 0.85) -> dict[str, float]:
        """Personalized PageRank from the seed concepts (HippoRAG-style ranking of related nodes)."""
        seeds = [s for s in seeds if s in self.g]
        if not seeds:
            return {}
        simple = nx.Graph(self.g.to_undirected())  # power iteration (no scipy needed)
        p = {n: (1.0 / len(seeds) if n in seeds else 0.0) for n in simple}
        r = dict(p)
        for _ in range(50):
            nxt = {n: (1 - alpha) * p[n] for n in simple}
            for u in simple:
                deg = simple.degree(u)
                if deg:
                    share = alpha * r[u] / deg
                    for v in simple.neighbors(u):
                        nxt[v] += share
                else:
                    nxt[u] += alpha * r[u]
            r = nxt
        return r

    def chunks_mentioning(self, concept_ids: Iterable[str]) -> dict[str, set[str]]:
        """chunk id -> the concepts (from the given set) it mentions."""
        want = set(concept_ids)
        out: dict[str, set[str]] = {}
        for u, v, d in self.g.edges(data=True):
            if d["type"] == "MENTIONS" and v in want:
                out.setdefault(u.removeprefix("chunk:"), set()).add(v)
        return out

    def verdict(self, action_id: str, context: str, stage: str) -> str | None:
        for _, v, d in self.g.out_edges(action_id, data=True):
            p = d["props"]
            if d["type"] in VERDICT_EDGES and p.get("context") == context and p.get("stage") == stage:
                return p.get("grade")
        return None

    def stats(self) -> dict[str, Any]:
        by_node: dict[str, int] = {}
        for d in self.nodes():
            by_node[d["type"]] = by_node.get(d["type"], 0) + 1
        by_edge: dict[str, int] = {}
        for d in self.edges():
            by_edge[d["type"]] = by_edge.get(d["type"], 0) + 1
        return {"version": self.version, "nodes": by_node, "edges": by_edge}
