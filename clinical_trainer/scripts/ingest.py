"""Build (or rebuild) the knowledge base from data/lectures: text chunks and lecture images.

    python -m scripts.ingest [--rebuild] [--no-images]

Images: every picture of at least 150 x 150 px goes to data/lecture_images/<lecture>/<sha256>.png and a
lecture_image row in DATABASE_URL (run the migrations first). The 4 Case 1 images get placeholder findings
marked UNVERIFIED until Dr. Mohamed checks them.
"""
import sys

from app.rag import KnowledgeBase

if __name__ == "__main__":
    kb = KnowledgeBase()
    n = kb.ingest(rebuild="--rebuild" in sys.argv)
    print(f"Indexed {n} chunks from {len(kb.lectures())} lectures: {', '.join(kb.lectures())}")
    if "--no-images" not in sys.argv:
        from sqlalchemy import create_engine

        from app.backend.config import backend_settings
        from app.lecture_images import extract_all
        from app.pg_store import save_images

        images = extract_all()
        added = save_images(create_engine(backend_settings.database_url), images, kb.embedder)
        print(f"Lecture images: {len(images)} found, {added} new rows, "
              f"{sum(1 for i in images if i.case_use)} used by Case 1 (findings unverified)")
