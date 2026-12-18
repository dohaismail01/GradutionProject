"""An LLM-free GraphRAG-style baseline for the retrieval experiment.

GraphRAG (Edge et al.) extracts entities with an LLM, builds an entity graph, finds communities (Leiden) and
answers from community summaries. Without an LLM key here, this baseline keeps the structure and swaps the
LLM steps for cheap ones: entities = frequent content terms per chunk, edges = co-occurrence in a chunk,
communities = Louvain, community 'summary' = the concatenated chunks. A query is matched to communities
with BM25, then chunks inside the best communities are ranked with BM25.
It is a structural baseline, not Microsoft GraphRAG or LightRAG; running those needs the LLM key
(see docs/experiments/README.md).
"""
from __future__ import annotations

from collections import Counter

import networkx as nx
from rank_bm25 import BM25Okapi

from app.retrieval import tokenize


class CommunityRetriever:
    def __init__(self, chunks: dict[str, dict], terms_per_chunk: int = 8, seed: int = 1):
        self.chunks = chunks
        df = Counter()
        toks = {cid: tokenize(c["text"]) for cid, c in chunks.items()}
        for t in toks.values():
            df.update(set(t))
        n = len(chunks) or 1
        g = nx.Graph()
        self.entities: dict[str, list[str]] = {}
        for cid, t in toks.items():
            tf = Counter(w for w in t if len(w) > 3 and not w.isdigit() and df[w] < 0.2 * n)
            ents = [w for w, _ in tf.most_common(terms_per_chunk)]
            self.entities[cid] = ents
            for i, a in enumerate(ents):
                for b in ents[i + 1:]:
                    w = g.get_edge_data(a, b, {}).get("weight", 0)
                    g.add_edge(a, b, weight=w + 1)
        comms = nx.community.louvain_communities(g, weight="weight", seed=seed) if g.number_of_nodes() else []
        self.comm_of = {e: i for i, c in enumerate(comms) for e in c}
        members: dict[int, list[str]] = {}
        for cid, ents in self.entities.items():
            votes = Counter(self.comm_of[e] for e in ents if e in self.comm_of)
            if votes:
                members.setdefault(votes.most_common(1)[0][0], []).append(cid)
        self.members = members
        self.comm_ids = list(members)
        self.comm_bm25 = BM25Okapi([tokenize(" ".join(chunks[c]["text"] for c in members[k])) for k in self.comm_ids])
        self.ids = list(chunks)
        self.chunk_bm25 = BM25Okapi([toks[c] for c in self.ids])
        self.communities = len(comms)

    def ranked(self, query: str, top_communities: int = 3, n: int = 50) -> list[str]:
        q = tokenize(query)
        cs = self.comm_bm25.get_scores(q)
        best = [self.comm_ids[i] for i in sorted(range(len(cs)), key=lambda i: -cs[i])[:top_communities]]
        allowed = {c for k in best for c in self.members[k]}
        s = self.chunk_bm25.get_scores(q)
        order = sorted(range(len(self.ids)), key=lambda i: -s[i])
        return [self.ids[i] for i in order if self.ids[i] in allowed][:n]
