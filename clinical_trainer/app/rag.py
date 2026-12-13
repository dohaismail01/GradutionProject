"""Knowledge base: lecture PDFs -> chunks -> embeddings -> in-memory retrieval.

Only the faculty lectures are indexed (content rule: no ESC guideline text, no outside sources).

The lecture text is extracted once (`python -m scripts.ingest`, needs PyMuPDF from requirements-dev.txt) into
data/kb/chunks.json, and the MiniLM vectors of those chunks into data/kb/vectors_<embedder>.npz. Both are committed, so
the deployed API needs neither PyMuPDF nor a vector database: 354 chunks are searched in memory with numpy.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import random
import re
import tarfile
import tempfile
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .config import settings

log = logging.getLogger("clinical_trainer.rag")
COLLECTION = "lectures"  # KnowledgeBase.name is f"{COLLECTION}_{embedder name}"

# --------------------------------------------------------------------------- embeddings
_STOP = set(
    "the a an and or of to in on for with is are was were be by as at it this that from which can may "
    "than then there their these those not no if but also such into per via".split()
)


class HashEmbedding:
    """Offline lexical embedding (hashing trick, unigrams + bigrams). Fallback when the ONNX
    model cannot be downloaded. Good enough for keyword-heavy medical slides."""

    DIM = 512

    @staticmethod
    def name() -> str:
        return "hash_embedding_v1"

    def _vec(self, text: str) -> list[float]:
        toks = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1]
        feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
        v = [0.0] * self.DIM
        for f in feats:
            h = int(hashlib.md5(f.encode()).hexdigest(), 16)
            v[h % self.DIM] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def __call__(self, texts: list[str]) -> np.ndarray:
        return np.array([self._vec(t) for t in texts], dtype=np.float32).reshape(len(texts), self.DIM)


class MiniLMEmbedding:
    """all-MiniLM-L6-v2 run with onnxruntime: the same model, tokenizer settings and pooling as ChromaDB's
    DefaultEmbeddingFunction, so vectors match what the ChromaDB version produced, without ChromaDB's ~300 MB of
    dependencies. The ~80 MB model is downloaded on first use (SHA-256 checked) into ChromaDB's usual cache folder,
    or into /tmp where that is not writable (Vercel)."""

    MODEL = "all-MiniLM-L6-v2"
    URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
    SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
    MAX_TOKENS = 256

    def __init__(self, cache_dir: Path | None = None) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_dir = self._ensure_model(cache_dir)
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=self.MAX_TOKENS)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        self.session = ort.InferenceSession(
            str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"]
        )

    @staticmethod
    def name() -> str:
        return "default"  # same name as ChromaDB's DefaultEmbeddingFunction

    @classmethod
    def _cache_candidates(cls, cache_dir: Path | None) -> list[Path]:
        if cache_dir:
            return [cache_dir]
        env = os.getenv("MODEL_CACHE_DIR")
        out = [Path(env)] if env else []
        out += [
            Path.home() / ".cache" / "chroma" / "onnx_models" / cls.MODEL,
            Path(tempfile.gettempdir()) / "onnx_models" / cls.MODEL,
        ]
        return out

    @classmethod
    def _ensure_model(cls, cache_dir: Path | None) -> Path:
        candidates = cls._cache_candidates(cache_dir)
        for base in candidates:  # already downloaded (e.g. by ChromaDB before this change)
            if (base / "onnx" / "model.onnx").is_file() and (base / "onnx" / "tokenizer.json").is_file():
                return base / "onnx"
        last: Exception | None = None
        for base in candidates:
            try:
                base.mkdir(parents=True, exist_ok=True)
                cls._download(base)
                return base / "onnx"
            except OSError as e:  # read-only folder: try the next one
                last = e
        raise RuntimeError(f"Could not download the {cls.MODEL} model: {last}")

    @classmethod
    def _download(cls, base: Path) -> None:
        log.warning("Downloading the %s embedding model (~80 MB) into %s", cls.MODEL, base)
        fd, tmp = tempfile.mkstemp(dir=base, suffix=".tar.gz")
        try:
            h = hashlib.sha256()
            with os.fdopen(fd, "wb") as f, urllib.request.urlopen(cls.URL, timeout=120) as r:
                while block := r.read(1 << 20):
                    h.update(block)
                    f.write(block)
            if h.hexdigest() != cls.SHA256:
                raise RuntimeError(f"{cls.MODEL} download is corrupt (SHA-256 mismatch)")
            with tarfile.open(tmp, "r:gz") as tar:
                members = [m for m in tar.getmembers() if m.isfile() and m.name.startswith("onnx/") and ".." not in m.name]
                try:
                    tar.extractall(base, members=members, filter="data")
                except TypeError:  # Python without tarfile extraction filters
                    tar.extractall(base, members=members)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def __call__(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch_size):
            enc = self.tokenizer.encode_batch(list(texts[i : i + batch_size]))
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            hidden = self.session.run(
                None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            )[0]
            m = mask[..., None].astype(np.float32)
            v = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)  # attention-weighted mean pooling
            out.append(v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None))
        return np.concatenate(out).astype(np.float32) if out else np.zeros((0, 384), np.float32)


def make_embedder(kind: str | None = None):
    """'default' = MiniLM ONNX model (better semantic search; downloads ~80 MB once).
    If it cannot be loaded (offline machine), fall back to the lexical hash embedder with a warning."""
    kind = kind or settings.embedder
    if kind == "hash":
        return HashEmbedding()
    try:
        ef = MiniLMEmbedding()
        ef(["warm-up"])  # loads the model now, so failures surface here
        return ef
    except Exception as e:  # pragma: no cover - depends on network
        log.warning(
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
CHUNKS_FILE = "chunks.json"


def _chunks_digest(chunks: list[Chunk]) -> str:
    return hashlib.sha256("\n".join(c.id for c in chunks).encode()).hexdigest()


class KnowledgeBase:
    """Lecture chunks + their vectors, held in memory (a few hundred chunks: a vector database is not needed).

    persist_dir holds chunks.json and vectors_<embedder>.npz. Missing or stale vectors are recomputed when first
    needed and saved if the folder is writable (on Vercel it is not, which is why they are committed)."""

    def __init__(self, persist_dir: Path | None = None, embedder=None):
        self.dir = Path(persist_dir or settings.kb_dir)
        self.embedder = embedder or make_embedder()
        self.name = f"{COLLECTION}_{self.embedder.name()}"
        self.chunks: list[Chunk] = self._load_chunks()
        self._vecs: np.ndarray | None = None

    # -- persistence
    def _load_chunks(self) -> list[Chunk]:
        f = self.dir / CHUNKS_FILE
        if not f.is_file():
            return []
        return [Chunk(**c) for c in json.loads(f.read_text(encoding="utf-8"))]

    @property
    def _vectors_file(self) -> Path:
        return self.dir / f"vectors_{self.embedder.name()}.npz"

    def _save(self, path: Path, write) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            write(path)
        except OSError as e:  # read-only deployment: keep it in memory only
            log.info("Not saving %s (%s)", path.name, e)

    def _vectors(self) -> np.ndarray:
        if self._vecs is not None and len(self._vecs) == len(self.chunks):
            return self._vecs
        digest = _chunks_digest(self.chunks)
        f = self._vectors_file
        if f.is_file():
            with np.load(f) as z:
                if str(z["digest"]) == digest and len(z["vectors"]) == len(self.chunks):
                    self._vecs = z["vectors"].astype(np.float32)
                    return self._vecs
        vecs = np.asarray(self.embedder([c.text for c in self.chunks]), dtype=np.float32)
        if isinstance(self.embedder, MiniLMEmbedding):  # the hash vectors are cheap: not worth a file
            self._save(f, lambda p: np.savez_compressed(p, vectors=vecs, digest=np.array(digest)))
        self._vecs = vecs
        return vecs

    # -- ingest
    def ingest(self, lectures_dir: Path | None = None, rebuild: bool = False) -> int:
        """Re-read the lecture PDFs (needs PyMuPDF) and write chunks.json. rebuild also recomputes the vectors."""
        chunks = build_chunks(lectures_dir or settings.lectures_dir)
        self.chunks = chunks
        self._vecs = None
        self._save(
            self.dir / CHUNKS_FILE,
            lambda p: p.write_text(json.dumps([asdict(c) for c in chunks], ensure_ascii=False, indent=0), encoding="utf-8"),
        )
        if rebuild:
            self._vectors_file.unlink(missing_ok=True)
        self._vectors()
        return len(chunks)

    def count(self) -> int:
        return len(self.chunks)

    def ensure_ready(self) -> None:
        if not self.chunks:
            self.ingest()
        self._vectors()

    # -- query
    def search(self, query: str, k: int = 4, lecture: str | None = None) -> list[dict]:
        self.ensure_ready()
        idx = [i for i, c in enumerate(self.chunks) if lecture is None or c.lecture == lecture]
        if not idx:
            return []
        q = np.asarray(self.embedder([query]), dtype=np.float32)[0]
        scores = self._vectors()[idx] @ q  # vectors are unit length: dot product = cosine similarity
        out = []
        for j in np.argsort(-scores, kind="stable")[:k]:
            c = self.chunks[idx[j]]
            out.append({"text": c.text, "lecture": c.lecture, "page": c.page, "score": float(scores[j])})
        return out

    def lectures(self) -> list[str]:
        self.ensure_ready()
        return sorted({c.lecture for c in self.chunks})

    def sample_chunk(self, lecture: str, rng: random.Random | None = None, min_chars: int = 350) -> dict:
        """Random substantive chunk from one lecture (used to generate placement questions)."""
        rng = rng or random.Random()
        self.ensure_ready()
        mine = [{"text": c.text, "lecture": c.lecture, "page": c.page} for c in self.chunks if c.lecture == lecture]
        pool = [c for c in mine if len(c["text"]) >= min_chars] or mine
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
