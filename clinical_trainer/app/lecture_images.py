"""Lecture image store (design: "Lecture images: what we have and how to store them").

The rule: the image file lives in file storage, its facts live in the database, and the knowledge graph
only points to it. The LLM never picks, describes or invents an image; it only ever gets an image id and
the findings text written by the team (checked by Dr. Mohamed).

- Ingestion extracts every picture of at least 150 x 150 px from each lecture PDF with PyMuPDF, saves it
  as PNG under data/lecture_images/<lecture>/<sha256>.png (content hash, so a picture repeated on
  several slides is stored once) and records lecture, page, bbox, size and the nearby figure caption.
- `CASE_IMAGES` marks the 4 pictures Case 1 uses (tamponade echo x2, dissection CT x2). Their findings are
  placeholders flagged unverified until Dr. Mohamed checks them; `verified_by` stays empty until then.
- `add_to_graph` adds one `image` node per stored picture (it holds only the image id) with
  IS_A -> investigation, FROM_LECTURE -> lecture and SHOWS -> finding edges. Every node carries its
  lecture, so a lecture's graph is a filter on that column.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .config import settings
from .rag import lecture_name

ROOT = Path(__file__).resolve().parents[1]
IMAGES_DIR = ROOT / "data" / "lecture_images"
MIN_PX = 150
UNVERIFIED = "UNVERIFIED (placeholder until Dr. Mohamed checks it): "


@dataclass
class LectureImage:
    id: str
    sha256: str
    lecture: str
    page: int
    index: int  # position of the picture on its page
    bbox: list[float]
    file_path: str  # relative to the clinical_trainer folder
    width: int
    height: int
    modality: str = "unknown"  # echo, ct, angio, ecg, cxr, diagram, photo, unknown
    view: str | None = None
    caption: str | None = None
    findings: str | None = None
    source_type: str = "lecture"  # lecture | real | synthetic | illustrative
    license: str = "Course lecture slides (internal teaching use)"
    verified_by: str | None = None
    verified_at: str | None = None
    shows: list[str] = field(default_factory=list)  # finding node ids
    investigation: str | None = None  # investigation node id (IS_A)
    case_use: dict[str, Any] = field(default_factory=dict)  # where Case 1 shows it

    def to_row(self) -> dict[str, Any]:
        return asdict(self)


# The 4 pictures Case 1 uses, keyed by the first 12 characters of the PNG's sha256 (lecture-image inventory).
CASE_IMAGES: dict[str, dict[str, Any]] = {
    "23b91d4462e2": {  # Pericardial p.9, Fig. 3
        "modality": "echo", "view": "apical four-chamber (systolic still frame)",
        "findings": UNVERIFIED + "pericardial effusion around the heart.",
        "shows": ["fnd:pericardial_effusion"], "investigation": "inv:echo",
        "case_use": {"case": "case1", "branch": "tamponade", "investigation": "echo"},
    },
    "2bf55f814b2a": {  # Pericardial p.13, Fig. 5
        "modality": "echo", "view": "subcostal",
        "findings": UNVERIFIED + "large pericardial effusion with right ventricular diastolic collapse (tamponade).",
        "shows": ["fnd:pericardial_effusion", "fnd:rv_diastolic_collapse"], "investigation": "inv:echo",
        "case_use": {"case": "case1", "branch": "tamponade", "investigation": "echo"},
    },
    "4b2803e03a0a": {  # Aorta p.4
        "modality": "ct", "view": "sagittal",
        "findings": UNVERIFIED + "aortic dissection: true lumen (T) and false lumen (F) separated by an intimal flap.",
        "shows": ["fnd:intimal_flap", "fnd:false_lumen"], "investigation": "inv:ct_aorta",
        "case_use": {"case": "case1", "branch": "dissection", "investigation": "ct_aorta",
                     "caution": "The lecture caption calls this a type B dissection; the case is type A. "
                                "Dr. Mohamed to decide whether it can be shown."},
    },
    "954cac515505": {  # Aorta p.5
        "modality": "ct", "view": "MSCT, ascending aorta",
        "findings": UNVERIFIED + "dissection of the ascending aorta (type A).",
        "shows": ["fnd:intimal_flap"], "investigation": "inv:ct_aorta",
        "case_use": {"case": "case1", "branch": "dissection", "investigation": "ct_aorta"},
    },
}

FINDINGS = {  # finding nodes the case images point to, and what each suggests
    "fnd:pericardial_effusion": ("Pericardial effusion", "Pericardial", "cx:tamponade"),
    "fnd:intimal_flap": ("Intimal flap", "Aorta", "dis:dissection"),
    "fnd:false_lumen": ("True and false lumen", "Aorta", "dis:dissection"),
    "fnd:rv_diastolic_collapse": ("Right ventricular diastolic collapse", "Pericardial", "cx:tamponade"),
}


def _caption(page, rect) -> str | None:
    """The figure caption on the slide: a 'Fig' line, else the first short text line just below the picture."""
    lines = []
    for b in page.get_text("blocks"):
        x0, y0, x1, y1, text = b[:5]
        text = re.sub(r"\s+", " ", text or "").strip()
        if text:
            lines.append((y0, x0, x1, text))
    figs = [t for _, _, _, t in lines if re.match(r"(?i)^fig(ure)?\.?\s*\d", t)]
    if figs and rect is not None:
        below = sorted((abs(y0 - rect.y1), t) for y0, _, _, t in lines if re.match(r"(?i)^fig", t))
        return below[0][1][:300]
    if rect is not None:
        near = sorted((y0 - rect.y1, t) for y0, x0, x1, t in lines
                      if 0 <= y0 - rect.y1 <= 40 and x1 > rect.x0 and x0 < rect.x1 and len(t) <= 200)
        if near and len(near[0][1]) >= 8:
            return near[0][1]
    return None


def extract_pdf(pdf: Path, out_dir: Path = IMAGES_DIR, min_px: int = MIN_PX) -> list[LectureImage]:
    """Every picture of at least min_px x min_px, saved once per lecture by content hash."""
    import pymupdf as fitz

    lecture = lecture_name(pdf)
    target = out_dir / lecture
    out: list[LectureImage] = []
    seen: set[str] = set()
    with fitz.open(pdf) as doc:
        for pno, page in enumerate(doc, start=1):
            for idx, img in enumerate(page.get_images(full=True)):
                xref = img[0]
                try:
                    pix = fitz.Pixmap(doc, xref)
                    if pix.width < min_px or pix.height < min_px:
                        continue
                    if pix.n - pix.alpha >= 4:  # CMYK -> RGB so every file is a plain PNG
                        pix = fitz.Pixmap(fitz.csRGB, pix)
                    png = pix.tobytes("png")
                except Exception:  # an image PyMuPDF cannot decode is skipped, never fatal
                    continue
                sha = hashlib.sha256(png).hexdigest()
                if sha in seen:
                    continue
                seen.add(sha)
                rects = page.get_image_rects(xref)
                rect = rects[0] if rects else None
                target.mkdir(parents=True, exist_ok=True)
                path = target / f"{sha}.png"
                if not path.exists():
                    path.write_bytes(png)
                im = LectureImage(
                    id=sha[:16], sha256=sha, lecture=lecture, page=pno, index=idx,
                    bbox=[round(v, 1) for v in rect] if rect is not None else [],
                    file_path=path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
                    width=pix.width, height=pix.height, caption=_caption(page, rect),
                )
                seed = CASE_IMAGES.get(sha[:12])
                if seed:
                    for k, v in seed.items():
                        setattr(im, k, v)
                out.append(im)
    return out


def extract_all(lectures_dir: Path | None = None, out_dir: Path = IMAGES_DIR) -> list[LectureImage]:
    images: list[LectureImage] = []
    for pdf in sorted(Path(lectures_dir or settings.lectures_dir).glob("*.pdf")):
        images += extract_pdf(pdf, out_dir)
    return images


def lecture_node_id(lecture: str) -> str:
    return "lec:" + re.sub(r"[^a-z0-9]+", "_", lecture.lower()).strip("_")


# Names to look for when the graph was built by the LLM (option C) and has no case-graph ids such as inv:echo.
ID_NAMES = {
    "cx:tamponade": ["cardiac tamponade", "tamponade", "pericardial tamponade"],
    "dis:dissection": ["aortic dissection", "acute aortic dissection", "dissection"],
    "inv:echo": ["echocardiography", "echocardiogram", "echo", "transthoracic echocardiography", "tte"],
    "inv:ct_aorta": ["ct aortography", "ct angiography", "cta", "computed tomography", "ct", "msct"],
    **{fid: [name] for fid, (name, _, _) in FINDINGS.items()},
}


def resolve_id(kg, cid: str) -> str | None:
    """`cid` if the graph has it, else the node whose name or synonym equals one of its known names."""
    if kg.g.has_node(cid):
        return cid
    from .knowledge.llm_graph import norm

    wanted = [norm(n) for n in ID_NAMES.get(cid, [])]
    by_name: dict[str, str] = {}
    for d in kg.nodes():
        if d["type"] in ("chunk", "image", "lecture"):
            continue
        for p in [d["name"], *d.get("synonyms", [])]:
            by_name.setdefault(norm(p), d["id"])
    return next((by_name[w] for w in wanted if w in by_name), None)


def add_to_graph(kg, images: list[LectureImage], only_case: bool = False) -> int:
    """Image nodes (holding only the image id) with IS_A, FROM_LECTURE and SHOWS edges. Works on the
    case-derived graph (ids such as inv:echo) and on the LLM-built graph (matched by name, see ID_NAMES)."""
    from .knowledge.schema import Edge, Node

    n = 0
    fmap: dict[str, str] = {}
    for fid, (name, lec, suggests) in FINDINGS.items():
        rid = resolve_id(kg, fid)
        if rid is None:
            kg.add_node(Node(id=fid, type="finding", name=name, props={"lecture": lec}))
            rid = fid
        fmap[fid] = rid
        target = resolve_id(kg, suggests)
        if target and target != rid:
            kg.add_edge(Edge(source=rid, target=target, type="SUGGESTS", props={"lecture": lec}))
    for im in images:
        if only_case and not im.case_use:
            continue
        lid = lecture_node_id(im.lecture)
        if not kg.g.has_node(lid):
            kg.add_node(Node(id=lid, type="lecture", name=f"{im.lecture} lecture", props={"lecture": im.lecture}))
        nid = f"img:{im.id}"
        kg.add_node(Node(id=nid, type="image", name=f"{im.modality} {im.lecture} p.{im.page}",
                         props={"image_id": im.id, "lecture": im.lecture, "page": im.page, "modality": im.modality,
                                "verified": bool(im.verified_by)}))
        kg.add_edge(Edge(source=nid, target=lid, type="FROM_LECTURE", props={"lecture": im.lecture, "page": im.page}))
        inv = resolve_id(kg, im.investigation) if im.investigation else None
        if inv:
            kg.add_edge(Edge(source=nid, target=inv, type="IS_A", props={"lecture": im.lecture}))
        for f in im.shows:
            f = fmap.get(f) or resolve_id(kg, f)
            if f:
                kg.add_edge(Edge(source=nid, target=f, type="SHOWS", props={"lecture": im.lecture, "page": im.page}))
        n += 1
    return n


def images_for(kg, target: str, modality: str | None = None) -> list[str]:
    """Image ids that SHOW a finding which SUGGESTS `target` (or that show `target` itself), by modality.
    Example: images_for(kg, "cx:tamponade", "echo")."""
    target = resolve_id(kg, target) or target
    if not kg.g.has_node(target):
        return []
    findings = {target} | {u for u, _, d in kg.g.in_edges(target, data=True) if d.get("type") == "SUGGESTS"}
    out = []
    for f in findings:
        for u, _, d in kg.g.in_edges(f, data=True):
            if d.get("type") == "SHOWS":
                props = kg.g.nodes[u].get("props", {})
                if modality is None or props.get("modality") == modality:
                    if props.get("image_id") not in out:
                        out.append(props.get("image_id"))
    return out


def _from_row(r: dict[str, Any]) -> LectureImage:
    return LectureImage(
        id=r["id"], sha256=r["sha256"], lecture=r["lecture_id"], page=r["page"], index=0, bbox=r.get("bbox") or [],
        file_path=r["file_path"], width=r["width"], height=r["height"], modality=r["modality"], view=r.get("view"),
        caption=r.get("caption"), findings=r.get("findings"), source_type=r.get("source_type") or "lecture",
        license=r.get("license"), verified_by=r.get("verified_by"), verified_at=r.get("verified_at"),
        shows=r.get("shows") or [], investigation=r.get("investigation"), case_use=r.get("case_use") or {},
    )


def ensure_store(engine, kg=None, embedder=None, lectures_dir: Path | None = None) -> list[LectureImage]:
    """At start-up: extract the lecture images once (when the table is empty), then put them in the graph.
    Re-extracts a missing file (e.g. a fresh clone where data/lecture_images is not committed)."""
    from sqlalchemy import func, select
    from sqlalchemy.orm import sessionmaker

    from .pg_store import LectureImageRow, save_images

    sf = sessionmaker(bind=engine, future=True)
    with sf() as db:
        count = db.scalar(select(func.count()).select_from(LectureImageRow))
        missing = count and any(not (ROOT / p).exists() for p in db.scalars(select(LectureImageRow.file_path)))
    if not count or missing:
        save_images(engine, extract_all(lectures_dir), embedder)
    with sf() as db:
        rows = [{c.name: getattr(r, c.name) for c in LectureImageRow.__table__.columns}
                for r in db.scalars(select(LectureImageRow))]
    images = [_from_row(r) for r in rows]
    if kg is not None:
        add_to_graph(kg, images)
    return images
