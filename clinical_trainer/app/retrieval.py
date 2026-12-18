"""Hybrid retrieval: BM25 + dense vectors fused with Reciprocal Rank Fusion (k = 60), plus graph expansion
from the knowledge graph, plus an optional learned weighted score (AI backbone design, 'Retrieval pipeline'
and 'Weighted retrieval').

Modes (the same ones the evaluation compares, scripts/eval_retrieval.py):
  dense     vector search only (the original pipeline)
  bm25      BM25 only
  rrf       BM25 + dense, RRF k = 60 (training-free baseline)
  graph     RRF of BM25, dense and the graph-proximity ranking (chunks that mention concepts near the query)
  weighted  non-negative weighted sum of features, weights fitted on the gold set (fit_weights)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from rank_bm25 import BM25Okapi

RRF_K = 60
MODES = ("dense", "bm25", "rrf", "graph", "weighted")
FEATURES = ("text", "graph", "lecture", "diagnosis", "action", "investigation")
_STOP = set("the a an and or of to in on for with is are was were be by as at it this that from which can may than "
            "then there their these those not no if but also such into per via you your".split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1]


def rrf(rankings: Iterable[list[str]], k: int = RRF_K) -> dict[str, float]:
    out: dict[str, float] = {}
    for ranking in rankings:
        for r, cid in enumerate(ranking):
            out[cid] = out.get(cid, 0.0) + 1.0 / (k + r + 1)
    return out


@dataclass
class Weights:
    w: dict[str, float] = field(default_factory=lambda: {"text": 1.0, "graph": 0.0, "lecture": 0.0, "diagnosis": 0.0,
                                                          "action": 0.0, "investigation": 0.0})


class HybridRetriever:
    def __init__(self, kb, kg=None, *, pool: int = 50, weights: Weights | None = None):
        self.kb, self.kg, self.pool = kb, kg, pool
        self.weights = weights or Weights()
        self.chunks = {c["id"]: c for c in kb.all_chunks()}
        self.ids = list(self.chunks)
        self.bm25 = BM25Okapi([tokenize(self.chunks[i]["text"]) for i in self.ids]) if self.ids else None
        if kg is not None and not kg.edges("MENTIONS"):
            kg.link_chunks(self.chunks.values())

    # ------------------------------------------------------------------ single rankings
    def bm25_rank(self, query: str, lecture: str | None = None, n: int | None = None) -> list[str]:
        if self.bm25 is None:
            return []
        scores = self.bm25.get_scores(tokenize(query))
        order = sorted(range(len(self.ids)), key=lambda i: -scores[i])
        out = [self.ids[i] for i in order if scores[i] > 0 and (lecture is None or self.chunks[self.ids[i]]["lecture"] == lecture)]
        return out[: n or self.pool]

    def dense_rank(self, query: str, lecture: str | None = None, n: int | None = None) -> list[str]:
        return [h["id"] for h in self.kb.search(query, k=n or self.pool, lecture=lecture)]

    def graph_info(self, query: str, seeds: Iterable[str] = ()) -> tuple[dict[str, float], dict[str, set[str]], set[str]]:
        """Graph proximity per chunk, concepts each chunk mentions, and the seed concepts."""
        if self.kg is None:
            return {}, {}, set()
        seed = set(seeds) | set(self.kg.find(query))
        dist = self.kg.expand(seed, hops=2)
        mentions = self.kg.chunks_mentioning(dist)
        prox = {cid: sum(1.0 / (1 + dist[c]) for c in cs) for cid, cs in mentions.items()}
        return prox, mentions, seed

    # ------------------------------------------------------------------ features
    def features(self, query: str, lecture: str | None = None, seeds: Iterable[str] = (),
                 lecture_hint: Iterable[str] = ()) -> dict[str, dict[str, float]]:
        bm, de = self.bm25_rank(query, lecture), self.dense_rank(query, lecture)
        fused = rrf([bm, de])
        prox, mentions, seed = self.graph_info(query, seeds)
        if lecture:
            prox = {c: v for c, v in prox.items() if self.chunks.get(c, {}).get("lecture") == lecture}
        cand = set(fused) | set(sorted(prox, key=lambda c: -prox[c])[: self.pool])
        top_text = max(fused.values(), default=1.0) or 1.0
        top_graph = max(prox.values(), default=1.0) or 1.0
        hint = {h.lower() for h in lecture_hint}
        types = {}
        if self.kg is not None:
            types = {n: self.kg.g.nodes[n].get("type") for c in mentions.values() for n in c}
        feats: dict[str, dict[str, float]] = {}
        for cid in cand:
            if cid not in self.chunks:
                continue
            ms = mentions.get(cid, set())
            feats[cid] = {
                "text": fused.get(cid, 0.0) / top_text,
                "graph": prox.get(cid, 0.0) / top_graph,
                "lecture": 1.0 if self.chunks[cid]["lecture"].lower() in hint else 0.0,
                "diagnosis": 1.0 if any(types.get(m) in ("disease", "complication") for m in ms) else 0.0,
                "action": 1.0 if any(m in seed and types.get(m) == "action" for m in ms) else 0.0,
                "investigation": 1.0 if any(types.get(m) == "investigation" for m in ms) else 0.0,
            }
        return feats

    # ------------------------------------------------------------------ search
    def ranked(self, query: str, mode: str = "graph", lecture: str | None = None, seeds: Iterable[str] = (),
               lecture_hint: Iterable[str] = ()) -> list[str]:
        if mode == "dense":
            return self.dense_rank(query, lecture)
        if mode == "bm25":
            return self.bm25_rank(query, lecture)
        if mode == "rrf":
            f = rrf([self.bm25_rank(query, lecture), self.dense_rank(query, lecture)])
            return sorted(f, key=lambda c: -f[c])
        if mode == "graph":
            prox, _, _ = self.graph_info(query, seeds)
            g_rank = [c for c in sorted(prox, key=lambda c: -prox[c])
                      if lecture is None or self.chunks.get(c, {}).get("lecture") == lecture][: self.pool]
            f = rrf([self.bm25_rank(query, lecture), self.dense_rank(query, lecture), g_rank])
            return sorted(f, key=lambda c: -f[c])
        if mode == "weighted":
            feats = self.features(query, lecture, seeds, lecture_hint)
            w = self.weights.w
            score = {c: sum(w.get(k, 0.0) * v for k, v in fv.items()) for c, fv in feats.items()}
            return sorted(score, key=lambda c: (-score[c], -feats[c]["text"]))
        raise ValueError(f"unknown mode {mode}")

    def search(self, query: str, k: int = 4, lecture: str | None = None, mode: str = "graph",
               seeds: Iterable[str] = (), lecture_hint: Iterable[str] = ()) -> list[dict[str, Any]]:
        """Same shape as KnowledgeBase.search, so callers can switch.
        Results are cached (LRU, 2048 entries): the same stage and option queries repeat for every student."""
        key = (query, k, lecture, mode, tuple(seeds), tuple(lecture_hint))
        cache = self.__dict__.setdefault("_cache", {})
        if key in cache:
            hit = cache.pop(key)
            cache[key] = hit
            return [dict(h) for h in hit]
        ids = self.ranked(query, mode, lecture, seeds, lecture_hint)[:k]
        out = []
        for r, cid in enumerate(ids):
            c = self.chunks[cid]
            out.append({"id": cid, "text": c["text"], "lecture": c["lecture"], "page": c["page"],
                        "score": round(1.0 / (r + 1), 4), "mode": mode})
        cache[key] = out
        if len(cache) > 2048:
            cache.pop(next(iter(cache)))
        return [dict(h) for h in out]

    # KnowledgeBase-compatible helpers so the retriever can stand in for it
    def lectures(self) -> list[str]:
        return self.kb.lectures()


# --------------------------------------------------------------------------- metrics
def ndcg_at(ranked: list[str], relevant: set[str], k: int = 5) -> float:
    dcg = sum(1.0 / math.log2(i + 2) for i, c in enumerate(ranked[:k]) if c in relevant)
    ideal = sum(1.0 / math.log2(i + 2) for i in range(min(k, len(relevant))))
    return dcg / ideal if ideal else 0.0


def recall_at(ranked: list[str], relevant: set[str], k: int = 5) -> float:
    return 1.0 if relevant & set(ranked[:k]) else 0.0


def mrr(ranked: list[str], relevant: set[str]) -> float:
    for i, c in enumerate(ranked):
        if c in relevant:
            return 1.0 / (i + 1)
    return 0.0


def fit_weights(train: list[tuple[dict[str, dict[str, float]], set[str]]], *, grid=(0.0, 0.25, 0.5, 1.0, 2.0),
                rounds: int = 3) -> Weights:
    """Coordinate ascent over non-negative weights, maximising mean nDCG@5 on the training queries.
    `train` holds, per query, the candidate features and the relevant chunk ids."""

    def score(w: dict[str, float]) -> float:
        tot = 0.0
        for feats, rel in train:
            s = {c: sum(w[k] * v for k, v in fv.items()) for c, fv in feats.items()}
            ranked = sorted(s, key=lambda c: (-s[c], -feats[c]["text"]))
            tot += ndcg_at(ranked, rel)
        return tot / max(1, len(train))

    w = {k: (1.0 if k == "text" else 0.0) for k in FEATURES}
    best = score(w)
    for _ in range(rounds):
        improved = False
        for k in FEATURES:
            for v in grid:
                if v == w[k]:
                    continue
                cand = {**w, k: v}
                if sum(cand.values()) == 0:
                    continue
                sc = score(cand)
                if sc > best + 1e-9:
                    best, w, improved = sc, cand, True
        if not improved:
            break
    return Weights(w)
