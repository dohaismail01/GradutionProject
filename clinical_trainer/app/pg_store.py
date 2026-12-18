"""PostgreSQL + pgvector knowledge base (architecture decision, 17 Dec: one PostgreSQL, ChromaDB dropped).

Same interface as rag.KnowledgeBase (ingest, count, ensure_ready, search, lectures, sample_chunk, all_chunks),
so the service, retrieval and placement code do not change. Chunks and their embeddings live in the
lecture_chunks table; the knowledge graph lives in kg_nodes / kg_edges (save_graph / load_graph).
Embeddings are computed when the lectures are ingested (offline); only the query is embedded at run time.

Used when DATABASE_URL points to PostgreSQL (VECTOR_STORE=auto) or VECTOR_STORE=pgvector.
SQLite development keeps the ChromaDB store.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, Integer, String, Text, create_engine, delete, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings
from .rag import build_chunks, make_embedder

JsonType = JSON().with_variant(JSONB(), "postgresql")


class KBase(DeclarativeBase):
    pass


def _vector_type():
    """A vector column without a fixed size, so MiniLM (384) and the offline hash embedder (512) share the table.
    With ~350 chunks an exact scan is a few ms; an HNSW index needs a fixed size (ALTER the column if the corpus grows)."""
    from pgvector.sqlalchemy import Vector

    return Vector()


class LectureChunk(KBase):
    __tablename__ = "lecture_chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    embedder: Mapped[str] = mapped_column(String(64), primary_key=True)  # one row per chunk and embedder
    lecture: Mapped[str] = mapped_column(String(80), index=True)
    page: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(_vector_type())


class KgNode(KBase):
    __tablename__ = "kg_nodes"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    type: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(300))
    synonyms: Mapped[list] = mapped_column(JsonType, default=list)
    props: Mapped[dict] = mapped_column(JsonType, default=dict)
    # every node carries its lecture, so a lecture's graph is a filter on this column (one unified graph)
    lecture_id: Mapped[str | None] = mapped_column(String(80), index=True)


class KgEdge(KBase):
    __tablename__ = "kg_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(120), index=True)
    target: Mapped[str] = mapped_column(String(120), index=True)
    type: Mapped[str] = mapped_column(String(24), index=True)
    props: Mapped[dict] = mapped_column(JsonType, default=dict)
    reviewed_by: Mapped[str | None] = mapped_column(String(80))


class LectureImageRow(KBase):
    """One picture from a lecture PDF. The file is in data/lecture_images (object storage when deployed);
    the facts are here; the knowledge graph's image node holds only this id. On PostgreSQL the migration
    adds text_embedding (pgvector) for caption + findings."""

    __tablename__ = "lecture_image"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    lecture_id: Mapped[str] = mapped_column(String(80), index=True)
    page: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list] = mapped_column(JsonType, default=list)
    file_path: Mapped[str] = mapped_column(String(300))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    modality: Mapped[str] = mapped_column(String(20), index=True)
    view: Mapped[str | None] = mapped_column(String(120))
    caption: Mapped[str | None] = mapped_column(Text)
    findings: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20), default="lecture")
    license: Mapped[str | None] = mapped_column(String(200))
    verified_by: Mapped[str | None] = mapped_column(String(80))
    verified_at: Mapped[str | None] = mapped_column(String(40))
    shows: Mapped[list] = mapped_column(JsonType, default=list)
    investigation: Mapped[str | None] = mapped_column(String(120))
    case_use: Mapped[dict] = mapped_column(JsonType, default=dict)


def save_images(engine, images, embedder=None) -> int:
    """Insert or update lecture_image rows. A row someone verified keeps its findings and verifier."""
    sf = sessionmaker(bind=engine, future=True)
    n = 0
    with sf() as db, db.begin():
        for im in images:
            row = db.get(LectureImageRow, im.id)
            data = im.to_row()
            data["lecture_id"] = data.pop("lecture")
            data.pop("index", None)
            if row is None:
                db.add(LectureImageRow(**data))
                n += 1
            elif not row.verified_by:
                for k, v in data.items():
                    setattr(row, k, v)
    if engine.dialect.name == "postgresql" and embedder is not None:
        _embed_images(engine, embedder)
    return n


def _embed_images(engine, emb) -> None:
    """pgvector embedding of caption + findings (text, not pixels), same embedder as the lecture chunks."""
    from sqlalchemy import text

    with engine.begin() as c:
        cols = {r[0] for r in c.execute(text("select column_name from information_schema.columns "
                                                "where table_name='lecture_image'"))}
        if "text_embedding" not in cols:
            return
        rows = c.execute(text("select id, coalesce(caption,'') || ' ' || coalesce(findings,'') || ' ' || modality "
                              "from lecture_image where text_embedding is null")).all()
    if not rows:
        return
    vecs = emb([r[1] for r in rows])
    with engine.begin() as c:
        for (iid, _), v in zip(rows, vecs):
            c.execute(text("update lecture_image set text_embedding = cast(:v as vector) where id = :id"),
                      {"v": "[" + ",".join(f"{float(x):.6f}" for x in v) + "]", "id": iid})


def get_image(engine, image_id: str) -> dict | None:
    sf = sessionmaker(bind=engine, future=True)
    with sf() as db:
        row = db.get(LectureImageRow, image_id)
        if row is None:
            return None
        return {c.name: getattr(row, c.name) for c in LectureImageRow.__table__.columns}


class PgVectorKnowledgeBase:
    def __init__(self, url: str, embedder=None, *, create: bool = True):
        self.engine = create_engine(url, future=True)
        self.sf = sessionmaker(bind=self.engine, future=True)
        self.embedder = embedder or make_embedder()
        self.name = self.embedder.name()
        if create:
            with self.engine.begin() as c:
                c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            KBase.metadata.create_all(self.engine, tables=[LectureChunk.__table__])

    # -- ingest (offline: embeddings are computed here, never at query time except for the query itself)
    def ingest(self, lectures_dir: Path | None = None, rebuild: bool = False) -> int:
        chunks = build_chunks(lectures_dir or settings.lectures_dir)
        with self.sf() as db, db.begin():
            if rebuild:
                db.execute(delete(LectureChunk).where(LectureChunk.embedder == self.name))
            have = set(db.scalars(select(LectureChunk.id).where(LectureChunk.embedder == self.name)))
            todo = [c for c in chunks if c.id not in have]
            for i in range(0, len(todo), 200):
                part = todo[i:i + 200]
                vecs = self.embedder([c.text for c in part])
                db.add_all(LectureChunk(id=c.id, embedder=self.name, lecture=c.lecture, page=c.page, text=c.text,
                                        embedding=list(map(float, v))) for c, v in zip(part, vecs))
        return len(chunks)

    def count(self) -> int:
        with self.sf() as db:
            return db.scalar(select(func.count()).select_from(LectureChunk).where(LectureChunk.embedder == self.name)) or 0

    def ensure_ready(self) -> None:
        if self.count() == 0:
            self.ingest()

    # -- query
    def search(self, query: str, k: int = 4, lecture: str | None = None) -> list[dict]:
        self.ensure_ready()
        qv = list(map(float, self.embedder([query])[0]))
        dist = LectureChunk.embedding.cosine_distance(qv)
        stmt = select(LectureChunk, dist.label("d")).where(LectureChunk.embedder == self.name)
        if lecture:
            stmt = stmt.where(LectureChunk.lecture == lecture)
        with self.sf() as db:
            rows = db.execute(stmt.order_by(dist).limit(k)).all()
        return [{"id": r.LectureChunk.id, "text": r.LectureChunk.text, "lecture": r.LectureChunk.lecture,
                 "page": r.LectureChunk.page, "score": 1 - float(r.d)} for r in rows]

    def lectures(self) -> list[str]:
        self.ensure_ready()
        with self.sf() as db:
            return sorted(set(db.scalars(select(LectureChunk.lecture).where(LectureChunk.embedder == self.name))))

    def all_chunks(self) -> list[dict]:
        self.ensure_ready()
        with self.sf() as db:
            rows = db.scalars(select(LectureChunk).where(LectureChunk.embedder == self.name)).all()
        return [{"id": r.id, "text": r.text, "lecture": r.lecture, "page": r.page} for r in rows]

    def sample_chunk(self, lecture: str, rng: random.Random | None = None, min_chars: int = 350) -> dict:
        rng = rng or random.Random()
        pool = [c for c in self.all_chunks() if c["lecture"] == lecture]
        big = [c for c in pool if len(c["text"]) >= min_chars]
        c = rng.choice(big or pool)
        return {"text": c["text"], "lecture": c["lecture"], "page": c["page"]}


# --------------------------------------------------------------------------- knowledge graph tables
def save_graph(engine, kg) -> int:
    """Replace the kg_nodes / kg_edges rows with the graph (chunk nodes and MENTIONS links are rebuilt at start)."""
    KBase.metadata.create_all(engine, tables=[KgNode.__table__, KgEdge.__table__])
    sf = sessionmaker(bind=engine, future=True)
    m = kg.to_map()
    with sf() as db, db.begin():
        db.execute(delete(KgEdge))
        db.execute(delete(KgNode))
        db.add_all(KgNode(id=n.id, type=n.type, name=n.name, synonyms=n.synonyms, props=n.props,
                          lecture_id=(n.props or {}).get("lecture"))
                   for n in m.nodes if n.type != "chunk")
        db.add_all(KgEdge(source=e.source, target=e.target, type=e.type, props=e.props, reviewed_by=e.reviewed_by)
                   for e in m.edges if e.type != "MENTIONS")
    return len(m.nodes)


def load_graph(engine):
    from .knowledge.graph import KnowledgeGraph
    from .knowledge.schema import DiseaseMap, Edge, Node

    sf = sessionmaker(bind=engine, future=True)
    with sf() as db:
        nodes = db.scalars(select(KgNode)).all()
        edges = db.scalars(select(KgEdge)).all()
    if not nodes:
        return None
    kg = KnowledgeGraph()
    kg.add_map(DiseaseMap(version="db",
                          nodes=[Node(id=n.id, type=n.type, name=n.name, synonyms=n.synonyms or [], props=n.props or {})
                                 for n in nodes],
                          edges=[Edge(source=e.source, target=e.target, type=e.type, props=e.props or {},
                                      reviewed_by=e.reviewed_by) for e in edges]))
    return kg


def make_knowledge_base(database_url: str, embedder=None):
    """ChromaDB for SQLite development, pgvector when the database is PostgreSQL (or VECTOR_STORE says so)."""
    from .rag import KnowledgeBase

    store = settings.vector_store
    if store == "pgvector" or (store == "auto" and database_url.startswith("postgresql")):
        return PgVectorKnowledgeBase(database_url, embedder)
    return KnowledgeBase(embedder=embedder)
