"""Retrieval experiment (AI backbone design, 'Evaluation methodology'; architecture experiments E2/E3).

    python -m scripts.eval_retrieval [--embedder hash|default] [--out docs/experiments]

Gold set: one query per (decision point, option) of Case 1, built from the case state as the pipeline does
(stage title + option label). Relevant chunks are SILVER labels: chunks of the option's anchor lecture(s) that
mention the option's key term. They are a first draft for the team and Dr. Mohamed to correct; results on
them are preliminary.

Compares: dense, BM25, RRF (k=60), RRF + graph expansion, learned weighted score (weights fitted on 70% of
the decision points, reported on the other 30%), and an LLM-free GraphRAG-style community baseline.
Reports Recall@5, nDCG@5, MRR and latency, with bootstrap 95% confidence intervals.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import tempfile
import time
from datetime import date
from pathlib import Path

from app.case_data import CASE1
from app.knowledge.case_graph import build_from_case
from app.knowledge.graph import terms_of
from app.rag import HashEmbedding, KnowledgeBase, make_embedder
from app.retrieval import HybridRetriever, fit_weights, mrr, ndcg_at, recall_at
from scripts.graphrag_baseline import CommunityRetriever

LECTURES = ["IHD", "Aorta", "Arrhythmia", "Valvular 1", "Valvular 2", "Heart Failure", "Pericardial", "CHD",
            "Hypertension", "Infective Endocarditis", "Myocardial", "PHTN"]


def lectures_of(anchor: str) -> list[str]:
    """Lecture names in an option's anchor such as "IHD / Pericardial"."""
    names = [p.strip().lower() for p in anchor.split("/")]
    return [lec for lec in LECTURES if lec.lower() in names]


def gold_set(retr: HybridRetriever, kg) -> list[dict]:
    items = []
    for stage in CASE1.stages.values():
        for o in stage.options:
            lecs = {l.lower() for l in lectures_of(o.anchor)}
            if not lecs:
                continue
            node = f"{'inv' if stage.kind == 'orders' else 'act'}:{o.id}"
            name = kg.g.nodes[node]["name"] if node in kg.g else o.label
            key = [t for t in terms_of(name) if len(t) > 3][:2] or terms_of(o.label)[:1]
            rel = {cid for cid, c in retr.chunks.items() if c["lecture"].lower() in lecs
                   and any(re.search(r"\b" + re.escape(k), c["text"].lower()) for k in key)}
            if not rel:
                continue
            items.append({"stage": stage.id, "option": o.id, "query": f"{stage.title}. {o.label}",
                          "seeds": [node], "lectures": sorted(lecs), "relevant": rel})
    return items


def bootstrap(vals: list[float], n: int = 1000, seed: int = 0) -> tuple[float, float]:
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(vals, k=len(vals))) for _ in range(n))
    return round(means[int(0.025 * n)], 3), round(means[int(0.975 * n)], 3)


def evaluate(name: str, rank_fn, items: list[dict]) -> dict:
    rec, nd, rr, lat = [], [], [], []
    for it in items:
        t0 = time.perf_counter()
        ranked = rank_fn(it)
        lat.append((time.perf_counter() - t0) * 1000)
        rec.append(recall_at(ranked, it["relevant"]))
        nd.append(ndcg_at(ranked, it["relevant"]))
        rr.append(mrr(ranked, it["relevant"]))
    return {"method": name, "queries": len(items),
            "recall@5": round(statistics.fmean(rec), 3), "recall@5_ci": bootstrap(rec),
            "ndcg@5": round(statistics.fmean(nd), 3), "ndcg@5_ci": bootstrap(nd),
            "mrr": round(statistics.fmean(rr), 3), "latency_ms_p50": round(statistics.median(lat), 1)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--embedder", default="hash")
    ap.add_argument("--out", default="docs/experiments")
    a = ap.parse_args()
    emb = HashEmbedding() if a.embedder == "hash" else make_embedder("default")
    kb = KnowledgeBase(Path(tempfile.mkdtemp()), emb)
    t0 = time.perf_counter()
    kb.ingest()
    t_index = time.perf_counter() - t0
    kg = build_from_case()
    t0 = time.perf_counter()
    retr = HybridRetriever(kb, kg)
    t_graph = time.perf_counter() - t0
    items = gold_set(retr, kg)

    stages = sorted({i["stage"] for i in items})
    rng = random.Random(42)
    rng.shuffle(stages)
    test_stages = set(stages[: max(1, round(0.3 * len(stages)))])
    train = [i for i in items if i["stage"] not in test_stages]
    test = [i for i in items if i["stage"] in test_stages]

    feats_train = [(retr.features(i["query"], seeds=i["seeds"], lecture_hint=i["lectures"]), i["relevant"]) for i in train]
    retr.weights = fit_weights(feats_train)
    comm = CommunityRetriever(retr.chunks)

    methods = {
        "dense": lambda i: retr.ranked(i["query"], "dense"),
        "bm25": lambda i: retr.ranked(i["query"], "bm25"),
        "rrf_k60": lambda i: retr.ranked(i["query"], "rrf"),
        "rrf_plus_graph": lambda i: retr.ranked(i["query"], "graph", seeds=i["seeds"]),
        "weighted_learned": lambda i: retr.ranked(i["query"], "weighted", seeds=i["seeds"], lecture_hint=i["lectures"]),
        "graphrag_style_communities": lambda i: comm.ranked(i["query"]),
    }
    res_all = [evaluate(n, f, items) for n, f in methods.items() if n != "weighted_learned"]
    res_test = [evaluate(n, f, test) for n, f in methods.items()]
    out = {
        "date": date.today().isoformat(),
        "embedder": emb.name() if hasattr(emb, "name") else str(emb),
        "chunks": len(retr.chunks),
        "gold_queries": len(items), "train_queries": len(train), "test_queries": len(test),
        "test_stages": sorted(test_stages),
        "index_seconds": round(t_index, 2), "graph_link_seconds": round(t_graph, 2),
        "graph": kg.stats(),
        "learned_weights": retr.weights.w,
        "all_queries": res_all,
        "held_out": res_test,
        "label_note": "Silver labels: anchor-lecture chunks that mention the option's key term. Preliminary.",
    }
    p = Path(a.out)
    p.mkdir(parents=True, exist_ok=True)
    tag = out["embedder"].replace("/", "_")
    (p / f"retrieval_{tag}.json").write_text(json.dumps(out, indent=2, default=list))
    lines = [f"# Retrieval experiment ({out['date']}, embedder {out['embedder']})", "",
             f"{out['chunks']} lecture chunks, {out['gold_queries']} gold queries (silver labels, preliminary). "
             f"Weights fitted on {out['train_queries']} queries, held-out set {out['test_queries']} queries "
             f"(stages: {', '.join(out['test_stages'])}).", "",
             f"Learned weights: {json.dumps(out['learned_weights'])}", "",
             "## All queries", "", "| Method | Recall@5 (95% CI) | nDCG@5 (95% CI) | MRR | p50 ms |", "|---|---|---|---|---|"]
    for r in res_all:
        lines.append(f"| {r['method']} | {r['recall@5']} {r['recall@5_ci']} | {r['ndcg@5']} {r['ndcg@5_ci']} | {r['mrr']} | {r['latency_ms_p50']} |")
    lines += ["", "## Held-out decision points", "", "| Method | Recall@5 (95% CI) | nDCG@5 (95% CI) | MRR | p50 ms |", "|---|---|---|---|---|"]
    for r in res_test:
        lines.append(f"| {r['method']} | {r['recall@5']} {r['recall@5_ci']} | {r['ndcg@5']} {r['ndcg@5_ci']} | {r['mrr']} | {r['latency_ms_p50']} |")
    (p / f"retrieval_{tag}.md").write_text("\n".join(lines) + "\n")
    if a.embedder == "default":  # the app reads these when RETRIEVAL_MODE=weighted
        Path("data/retrieval_weights.json").write_text(json.dumps(
            {"weights": out["learned_weights"], "embedder": out["embedder"], "date": out["date"],
             "fitted_on": f"{out['train_queries']} Case 1 queries (silver labels)"}, indent=2))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
