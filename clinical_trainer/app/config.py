"""Central configuration, read from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    openrouter_api_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", ""))
    model_id: str = field(default_factory=lambda: os.getenv("MODEL_ID", "deepseek/deepseek-v4-flash-0731:free"))
    fallback_model_id: str = field(default_factory=lambda: os.getenv("FALLBACK_MODEL_ID", "openrouter/free"))
    output_mode: str = field(default_factory=lambda: os.getenv("OUTPUT_MODE", "prompted"))  # prompted | tool
    embedder: str = field(default_factory=lambda: os.getenv("EMBEDDER", "default"))  # default | hash
    chroma_dir: Path = field(default_factory=lambda: ROOT / os.getenv("CHROMA_DIR", "data/chroma"))
    lectures_dir: Path = ROOT / "data" / "lectures"
    case_dir: Path = ROOT / "data" / "case"
    # retrieval: dense | bm25 | rrf | graph | weighted (weighted needs data/retrieval_weights.json)
    retrieval_mode: str = field(default_factory=lambda: os.getenv("RETRIEVAL_MODE", "rrf"))
    retrieval_weights: Path = field(default_factory=lambda: ROOT / "data" / "retrieval_weights.json")
    knowledge_graph: Path = field(default_factory=lambda: ROOT / os.getenv("KNOWLEDGE_GRAPH", "data/knowledge_graph.json"))
    # Knowledge graph source. llm = built by the LLM from the lecture chunks (GraphRAG:
    # python -m scripts.build_knowledge --llm, written to data/knowledge_graph_llm.json); case = derived from
    # the Case 1 blueprint. Until the LLM graph has been built, the case-derived graph is used as a fallback.
    knowledge_graph_source: str = field(default_factory=lambda: os.getenv("KNOWLEDGE_GRAPH_SOURCE", "llm"))
    knowledge_graph_llm: Path = field(
        default_factory=lambda: ROOT / os.getenv("KNOWLEDGE_GRAPH_LLM", "data/knowledge_graph_llm.json"))
    # Final architecture (section 7): only triples the expert approved enter the graph. An approved edge has
    # reviewed_by set. KG_APPROVED_ONLY=0 uses every extracted triple (for experiments only).
    kg_approved_only: bool = field(default_factory=lambda: os.getenv("KG_APPROVED_ONLY", "1") != "0")
    vector_store: str = field(default_factory=lambda: os.getenv("VECTOR_STORE", "auto"))  # auto | chroma | pgvector
    placement_questions: int = 10
    llm_timeout_s: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_S", "60")))
    # time budget for one graph-extraction call (per chunk)
    graph_timeout_s: float = field(default_factory=lambda: float(os.getenv("BUDGET_GRAPH_S", "60")))


settings = Settings()
