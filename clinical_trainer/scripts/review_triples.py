"""Expert check of the LLM-extracted triples (final architecture, section 7: only approved triples enter the graph).

    python -m scripts.review_triples export review.csv            # one row per triple, with the lecture text it came from
    python -m scripts.review_triples export review.csv --lecture IHD   # one lecture at a time (the expert has ~30 min)
    python -m scripts.review_triples import review.csv --by "Dr. Mohamed"

In the CSV the expert fills `decision` with: approve | reject | (empty = not reviewed yet), and may set `weight`
(e.g. ideal action, harmful if ignored, key finding). Approved triples get reviewed_by and the weight; rejected ones
are removed from data/knowledge_graph_llm.json. Until a lecture has approved triples, the app keeps using the
Case 1 graph (KG_APPROVED_ONLY=1). The expert review page (PROPOSED in the architecture) will replace this CSV.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from app.config import settings
from app.knowledge.graph import KnowledgeGraph

FIELDS = ["edge_key", "subject", "relation", "object", "lecture", "pages", "support", "evidence", "decision", "weight",
          "reviewed_by"]


def _chunk_text(kb_chunks: dict[str, dict], ids: list[str]) -> str:
    return " | ".join(f"[{kb_chunks[i]['lecture']} p.{kb_chunks[i]['page']}] {kb_chunks[i]['text'][:300]}"
                      for i in ids[:2] if i in kb_chunks)


def export(path: Path, lecture: str | None) -> int:
    from scripts.build_knowledge import _kb

    kg = KnowledgeGraph.load_json(settings.knowledge_graph_llm)
    chunks = {c["id"]: c for c in _kb().all_chunks()}
    n = 0
    with path.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig so Excel opens it correctly
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for u, v, k, d in sorted(kg.g.edges(keys=True, data=True)):
            p = d.get("props", {})
            if d["type"] == "MENTIONS" or (lecture and lecture not in (p.get("lectures") or [p.get("lecture")])):
                continue
            w.writerow({"edge_key": f"{u}|{v}|{k}", "subject": kg.g.nodes[u]["name"], "relation": d["type"],
                        "object": kg.g.nodes[v]["name"], "lecture": ", ".join(p.get("lectures") or [p.get("lecture") or ""]),
                        "pages": ", ".join(sorted(set(kg.g.nodes[u]["props"].get("pages", [])))[:3]),
                        "support": p.get("support", ""), "evidence": _chunk_text(chunks, p.get("evidence", [])),
                        "decision": "approve" if d.get("reviewed_by") else "", "weight": p.get("weight", ""),
                        "reviewed_by": d.get("reviewed_by") or ""})
            n += 1
    return n


def import_(path: Path, by: str) -> dict[str, int]:
    kg = KnowledgeGraph.load_json(settings.knowledge_graph_llm)
    stats = {"approved": 0, "rejected": 0, "unchanged": 0}
    with path.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            u, v, k = row["edge_key"].split("|", 2)
            if not kg.g.has_edge(u, v, k):
                continue
            dec = (row.get("decision") or "").strip().lower()
            if dec == "approve":
                e = kg.g.edges[u, v, k]
                e["reviewed_by"] = row.get("reviewed_by") or by
                if row.get("weight"):
                    e.setdefault("props", {})["weight"] = row["weight"].strip()
                stats["approved"] += 1
            elif dec == "reject":
                kg.g.remove_edge(u, v, k)
                stats["rejected"] += 1
            else:
                stats["unchanged"] += 1
    kg.save_json(settings.knowledge_graph_llm)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["export", "import"])
    ap.add_argument("csv")
    ap.add_argument("--lecture")
    ap.add_argument("--by", default="expert")
    a = ap.parse_args()
    if a.action == "export":
        print(f"{export(Path(a.csv), a.lecture)} triples -> {a.csv}")
    else:
        print(json.dumps(import_(Path(a.csv), a.by)))


if __name__ == "__main__":
    main()
