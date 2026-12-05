"""Build (or rebuild) the ChromaDB knowledge base from data/lectures.   python -m scripts.ingest [--rebuild]"""
import sys

from app.rag import KnowledgeBase

if __name__ == "__main__":
    kb = KnowledgeBase()
    n = kb.ingest(rebuild="--rebuild" in sys.argv)
    print(f"Indexed {n} chunks from {len(kb.lectures())} lectures: {', '.join(kb.lectures())}")
