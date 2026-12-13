import pytest

from app.rag import HashEmbedding, KnowledgeBase


@pytest.fixture(scope="session")
def kb(tmp_path_factory):
    d = tmp_path_factory.mktemp("kb")
    k = KnowledgeBase(d, HashEmbedding())
    k.ingest()
    return k
