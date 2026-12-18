import pytest

from app.rag import HashEmbedding, KnowledgeBase


@pytest.fixture(scope="session")
def kb(tmp_path_factory):
    d = tmp_path_factory.mktemp("chroma")
    k = KnowledgeBase(d, HashEmbedding())
    k.ingest()
    return k


@pytest.fixture(autouse=True)
def _no_lecture_images(monkeypatch):
    """12 PDFs take ~8 s to scan; tests/test_lecture_images.py turns it on."""
    monkeypatch.setenv("LECTURE_IMAGES", "0")
