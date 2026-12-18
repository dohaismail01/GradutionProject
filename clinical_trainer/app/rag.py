"""Knowledge base: lecture PDFs -> chunks -> ChromaDB -> retrieval.

Only the faculty lectures are indexed (content rule: no ESC guideline text, no outside sources).
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings

from .config import settings

COLLECTION = "lectures"  # actual name is f"{COLLECTION}_{embedder name}" so embedders never clash


# --------------------------------------------------------------------------- embeddings
_STOP = set(
    "the a an and or of to in on for with is are was were be by as at it this that from which can may "
    "than then there their these those not no if but also such into per via".split()
)


class HashEmbedding(EmbeddingFunction[Documents]):
    """Offline lexical embedding (hashing trick, unigrams + bigrams). Fallback when the ONNX
    model cannot be downloaded. Good enough for keyword-heavy medical slides."""

    DIM = 512

    def __init__(self) -> None:
        pass

    @staticmethod
    def name() -> str:
        return "hash_embedding_v1"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "HashEmbedding":
        return HashEmbedding()

    def _vec(self, text: str) -> list[float]:
        toks = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1]
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        v = [0.0] * self.DIM
        for f in feats:
            h = int(hashlib.md5(f.encode()).hexdigest(), 16)
            v[h % self.DIM] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002
        return [self._vec(t) for t in input]


def make_embedder(kind: str | None = None):
    """'default' = ChromaDB's MiniLM ONNX model (better semantic search; downloads ~80 MB once).
    If it cannot be loaded (offline machine), fall back to the lexical hash embedder with a warning."""
    kind = kind or settings.embedder
    if kind == "hash":
        return HashEmbedding()
    try:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        ef = DefaultEmbeddingFunction()
        ef(["warm-up"])  # forces the model download/load now, so failures surface here
        return ef
    except Exception as e:  # pragma: no cover - depends on network
        import logging

        logging.getLogger("clinical_trainer.rag").warning(
            "Default embedder unavailable (%s); using the offline hash embedder instead.", e
        )
        return HashEmbedding()


# --------------------------------------------------------------------------- ingestion
@dataclass
class Chunk:
    id: str
    text: str
    lecture: str
    page: int


def lecture_name(path: Path) -> str:
    return path.stem.replace(" AAST", "").strip()


def extract_pages(pdf: Path) -> list[tuple[int, str]]:
    import pymupdf as fitz  # PyMuPDF

    out = []
    with fitz.open(pdf) as doc:
        for i, page in enumerate(doc, start=1):
            txt = page.get_text("text") or ""
            txt = re.sub(r"[ \t]+", " ", txt)
            txt = re.sub(r"\n{3,}", "\n\n", txt).strip()
            if txt:
                out.append((i, txt))
    return out


def chunk_page(text: str, max_chars: int = 900, overlap: int = 150) -> list[str]:
    """Split on blank lines / line groups, pack into ~max_chars chunks with small overlap."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    cur = ""
    for p in paras:
        if len(cur) + len(p) + 1 <= max_chars:
            cur = f"{cur}\n{p}".strip()
        else:
            if cur:
                chunks.append(cur)
            if len(p) > max_chars:  # very long paragraph: hard split
                for i in range(0, len(p), max_chars - overlap):
                    chunks.append(p[i : i + max_chars])
                cur = ""
            else:
                tail = cur[-overlap:] if cur else ""
                cur = f"{tail}\n{p}".strip() if tail else p
    if cur:
        chunks.append(cur)
    return [c for c in chunks if len(c) >= 60]


def build_chunks(lectures_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for pdf in sorted(lectures_dir.glob("*.pdf")):
        name = lecture_name(pdf)
        for page_no, text in extract_pages(pdf):
            for j, c in enumerate(chunk_page(text)):
                cid = hashlib.md5(f"{name}|{page_no}|{j}|{c[:40]}".encode()).hexdigest()
                chunks.append(Chunk(cid, c, name, page_no))
    return chunks


# --------------------------------------------------------------------------- store
class KnowledgeBase:
    def __init__(self, persist_dir: Path | None = None, embedder=None):
        persist_dir = persist_dir or settings.chroma_dir
        persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(persist_dir))
        self.embedder = embedder or make_embedder()
        self.name = f"{COLLECTION}_{self.embedder.name()}"
        self.col = self.client.get_or_create_collection(
            self.name, embedding_function=self.embedder, metadata={"hnsw:space": "cosine"}
        )

    # -- ingest
    def ingest(self, lectures_dir: Path | None = None, rebuild: bool = False) -> int:
        lectures_dir = lectures_dir or settings.lectures_dir
        if rebuild:
            self.client.delete_collection(self.name)
            self.col = self.client.get_or_create_collection(
                self.name, embedding_function=self.embedder, metadata={"hnsw:space": "cosine"}
            )
        chunks = build_chunks(lectures_dir)
        B = 200
        for i in range(0, len(chunks), B):
            part = chunks[i : i + B]
            self.col.upsert(
                ids=[c.id for c in part],
                documents=[c.text for c in part],
                metadatas=[{"lecture": c.lecture, "page": c.page} for c in part],
            )
        return len(chunks)

    def count(self) -> int:
        return self.col.count()

    def ensure_ready(self) -> None:
        if self.count() == 0:
            self.ingest()

    # -- query
    def search(self, query: str, k: int = 4, lecture: str | None = None) -> list[dict]:
        self.ensure_ready()
        where = {"lecture": lecture} if lecture else None
        res = self.col.query(query_texts=[query], n_results=k, where=where)
        out = []
        for cid, doc, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
            out.append({"id": cid, "text": doc, "lecture": meta["lecture"], "page": meta["page"], "score": 1 - dist})
        return out

    def all_chunks(self) -> list[dict]:
        """Every chunk (id, text, lecture, page): used to build the BM25 index and the chunk-concept links."""
        self.ensure_ready()
        got = self.col.get(include=["documents", "metadatas"])
        return [{"id": i, "text": d, "lecture": m["lecture"], "page": m["page"]}
                for i, d, m in zip(got["ids"], got["documents"], got["metadatas"])]

    def lectures(self) -> list[str]:
        self.ensure_ready()
        got = self.col.get(include=["metadatas"])
        return sorted({m["lecture"] for m in got["metadatas"]})

    def sample_chunk(self, lecture: str, rng: random.Random | None = None, min_chars: int = 350) -> dict:
        """Random substantive chunk from one lecture (used to generate placement questions)."""
        rng = rng or random.Random()
        self.ensure_ready()
        got = self.col.get(where={"lecture": lecture}, include=["documents", "metadatas"])
        pool = [
            {"text": d, "lecture": m["lecture"], "page": m["page"]}
            for d, m in zip(got["documents"], got["metadatas"])
            if len(d) >= min_chars
        ] or [
            {"text": d, "lecture": m["lecture"], "page": m["page"]}
            for d, m in zip(got["documents"], got["metadatas"])
        ]
        return rng.choice(pool)


def format_context(chunks: list[dict], max_chars: int = 2400) -> str:
    parts, used = [], 0
    for c in chunks:
        t = f"[{c['lecture']} p.{c['page']}] {c['text']}"
        if used + len(t) > max_chars:
            break
        parts.append(t)
        used += len(t)
    return "\n\n".join(parts)
