"""Re-extract data/lectures into data/kb (chunks.json + MiniLM vectors).   python -m scripts.ingest [--rebuild]

Run it after adding or changing a lecture PDF, then commit data/kb. Needs requirements-dev.txt (PyMuPDF)."""
import sys

from app.rag import KnowledgeBase

if __name__ == "__main__":
    kb = KnowledgeBase()
    n = kb.ingest(rebuild="--rebuild" in sys.argv)
    print(f"Indexed {n} chunks from {len(kb.lectures())} lectures: {', '.join(kb.lectures())}")
