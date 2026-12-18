"""Lecture image store: extraction, lecture_image rows, image nodes in the graph, GET /images/{id}."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import lecture_images as li
from app.backend.db import make_engine
from app.backend.migrate import upgrade_head
from app.config import settings
from app.knowledge.case_graph import build_from_case
from app.pg_store import get_image, save_images


@pytest.fixture(scope="module")
def two_lectures(tmp_path_factory):
    """Only the Aorta and Pericardial PDFs (where the 4 case images are), to keep the test quick."""
    d = tmp_path_factory.mktemp("lectures")
    for name in ("Aorta AAST.pdf", "Pericardial AAST.pdf"):
        (d / name).symlink_to(settings.lectures_dir / name)
    return d


@pytest.fixture(scope="module")
def images(two_lectures):
    return li.extract_all(two_lectures)


def test_extraction_skips_small_and_duplicate_pictures(images):
    assert images and all(i.width >= li.MIN_PX and i.height >= li.MIN_PX for i in images)
    assert len({i.sha256 for i in images}) == len(images)
    for i in images:
        p = li.ROOT / i.file_path
        assert p.is_file() and p.name == f"{i.sha256}.png" and p.parent.name == i.lecture


def test_the_four_case_images_are_seeded_and_unverified(images):
    case = [i for i in images if i.case_use]
    assert sorted((i.lecture, i.page, i.modality) for i in case) == [
        ("Aorta", 4, "ct"), ("Aorta", 5, "ct"), ("Pericardial", 9, "echo"), ("Pericardial", 13, "echo")]
    for i in case:
        assert i.findings.startswith("UNVERIFIED") and i.verified_by is None and i.source_type == "lecture"
    assert "type B" in next(i for i in case if i.page == 4).case_use["caution"]


def test_image_nodes_and_edges_in_the_graph(images):
    kg = build_from_case()
    n = li.add_to_graph(kg, images)
    assert n == len(images)
    node = kg.g.nodes[f"img:{next(i.id for i in images if i.page == 13 and i.lecture == 'Pericardial')}"]
    assert node["type"] == "image" and node["props"]["lecture"] == "Pericardial" and not node["props"]["verified"]
    types = {d["type"] for _, _, d in kg.g.out_edges(f"img:{images[0].id}", data=True)}
    assert "FROM_LECTURE" in types
    echo = li.images_for(kg, "cx:tamponade", "echo")
    ct = li.images_for(kg, "dis:dissection", "ct")
    assert len(echo) == 2 and len(ct) == 2
    assert li.images_for(kg, "cx:tamponade", "ct") == []
    kg.to_map()  # every new node and edge type validates


def test_rows_keep_a_verified_finding(images, tmp_path):
    url = f"sqlite:///{(tmp_path / 'img.db').as_posix()}"
    upgrade_head(url)
    eng = make_engine(url)
    assert save_images(eng, images) == len(images)
    one = next(i for i in images if i.case_use)
    from sqlalchemy.orm import sessionmaker

    from app.pg_store import LectureImageRow

    with sessionmaker(bind=eng)() as db, db.begin():
        r = db.get(LectureImageRow, one.id)
        r.findings, r.verified_by = "Checked text", "Dr. Mohamed"
    assert save_images(eng, images) == 0  # re-ingest adds nothing and keeps the checked row
    assert get_image(eng, one.id)["findings"] == "Checked text"


def test_images_route_serves_file_and_info(kb, two_lectures, tmp_path, monkeypatch):
    from tests.test_backend_api import build, register

    url = f"sqlite:///{(tmp_path / 'app.db').as_posix()}"
    upgrade_head(url)
    monkeypatch.setenv("LECTURE_IMAGES", "1")
    monkeypatch.setattr(li, "extract_all", lambda d=None, o=li.IMAGES_DIR: li.__dict__["_orig_extract_all"](two_lectures, o))
    app, svc, sf = build(kb, url)
    with TestClient(app) as c:
        assert c.get("/images/abc").status_code == 401  # login needed
        register(c)
        img = next(i for i in app.state.images if i.page == 9 and i.lecture == "Pericardial" and i.case_use)
        r = c.get(f"/images/{img.id}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
        info = c.get(f"/images/{img.id}/info").json()
        assert info["verified"] is False and info["findings"].startswith("UNVERIFIED") and info["modality"] == "echo"
        assert c.get("/images/nope").status_code == 404
        assert li.images_for(svc.deps.kg, "cx:tamponade", "echo")  # the running graph has the image nodes


li._orig_extract_all = li.extract_all
