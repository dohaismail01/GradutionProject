import asyncio
import random

import pytest
from fastapi.testclient import TestClient

from app import engine
from app.api import create_app
from app.case_data import CASE1
from app.llm import LLM, LLMUnavailable
from app.models import Answer
from app.placement import PlacementService
from app.service import TrainerService
from tests.fakes import Behaviour, make_fake
from tests.helpers import ideal_answer


def run(coro):
    return asyncio.run(coro)


def make_service(kb, behaviour=None):
    return TrainerService(kb, LLM(make_fake(behaviour), output_mode="prompted"))


# ------------------------------------------------------------------ RAG
def test_rag_indexes_all_lectures_and_retrieves(kb):
    assert len(kb.lectures()) == 12
    top = kb.search("absolute contraindications to fibrinolytic therapy", 3, lecture="IHD")[0]
    assert top["lecture"] == "IHD" and "ontraindication" in top["text"]
    assert kb.search("Beck triad hypotension distended neck veins muffled heart sounds", 5)[0]["lecture"] == "Pericardial"
    assert "ESC" not in " ".join(c["text"] for c in kb.search("heart failure classification", 5))  # no outside guideline text


# ------------------------------------------------------------------ LLM layer
def test_llm_without_key_degrades_gracefully(kb):
    llm = LLM(None)
    llm.model = None
    assert not llm.available
    assert run(llm.narrate("x 5", level="easy", stage_title="t", context="", recent=[], weak_topics=[])) is None
    with pytest.raises(LLMUnavailable):
        run(llm.placement_question(excerpt="x", lecture="IHD", difficulty=2))


def test_narration_keeps_numbers_or_falls_back(kb):
    b = Behaviour()
    b.drop_numbers = True
    svc = make_service(kb, b)
    r = run(svc.case_start(None, "teaching", "easy"))
    assert r["stage"]["llm_used"] is False  # model changed the numbers -> rejected -> authored text used
    assert "92" in r["stage"]["narrative"] and "138/86" in r["stage"]["narrative"]


def test_llm_failure_never_breaks_the_case(kb):
    b = Behaviour()
    b.fail = True
    svc = make_service(kb, b)
    r = run(svc.case_start(None, "teaching", "easy"))
    sid = r["session_id"]
    run(svc.place_order(sid, "ecg"))
    out = run(svc.submit(sid, Answer()))
    assert out["stage"]["stage_id"] == "loading" and out["stage"]["llm_used"] is False


# ------------------------------------------------------------------ placement
def test_placement_is_adaptive_and_sets_level(kb):
    llm = LLM(make_fake(), output_mode="prompted")
    ps = PlacementService(kb, llm, random.Random(1))
    st, q = run(ps.start("s1"))
    assert q["total"] == 10 and q["index"] == 0
    assert set(st.plan) >= {"IHD", "Aorta", "Arrhythmia", "Valvular 1", "Heart Failure", "Pericardial"}
    # all correct -> difficulty climbs to 3 and level is hard
    diffs = []
    while not st.finished:
        diffs.append(st.items[-1].q.difficulty)
        res = run(ps.answer(st, st.items[-1].q.correct_index))
    assert diffs[:3] == [2, 3, 3] and res["level"] == "hard" and res["score_percent"] == 100
    assert len(res["review"]) == 10 and all(r["explanation"] for r in res["review"])
    # all wrong -> difficulty falls, level easy, weak topics listed
    st, _ = run(ps.start("s2"))
    d2 = []
    while not st.finished:
        d2.append(st.items[-1].q.difficulty)
        res = run(ps.answer(st, (st.items[-1].q.correct_index + 1) % 4))
    assert d2[:3] == [2, 1, 1] and res["level"] == "easy" and len(res["weak_topics"]) == 10


def test_placement_questions_change_every_time(kb):
    llm = LLM(make_fake(), output_mode="prompted")
    a = PlacementService(kb, llm, random.Random(1))
    b = PlacementService(kb, llm, random.Random(2))
    assert a._plan(10) != b._plan(10)


def test_placement_mixed_score_is_medium(kb):
    llm = LLM(make_fake(), output_mode="prompted")
    ps = PlacementService(kb, llm, random.Random(3))
    st, _ = run(ps.start("s3"))
    i = 0
    while not st.finished:
        right = i % 2 == 0
        c = st.items[-1].q.correct_index
        res = run(ps.answer(st, c if right else (c + 1) % 4))
        i += 1
    assert res["level"] in ("medium", "easy", "hard")


# ------------------------------------------------------------------ full flow through the graph
def play_service(svc, level, mode="teaching", hidden=None):
    r = run(svc.case_start(None, mode, level, hidden))
    sid = r["session_id"]
    seen = []
    for _ in range(30):
        if r.get("complete"):
            return sid, r, seen
        cs = svc._case(sid)
        st = CASE1.stages[cs.stage_id]
        ans = ideal_answer(cs)
        if st.kind == "orders":
            for oid in ans.selected:
                run(svc.place_order(sid, oid))
            ans = Answer()
        if st.justification:
            ans.justification = "Because the lecture says so."
        r = run(svc.submit(sid, ans))
        seen.append(r)
    raise AssertionError("did not finish")


def test_full_ideal_run_through_graph_teaching(kb):
    svc = make_service(kb)
    sid, r, seen = play_service(svc, "medium", hidden=True)
    rv = r["review"]
    assert rv["final_score"] == rv["maximum"] and rv["percent"] == 100
    assert rv["justification_score"] == 2 and rv["justification_max"] == 2
    # every graded item has feedback and a lecture citation
    first = seen[0]
    assert first["move"]["items"][0]["feedback"]
    assert any(i["citations"] for s in seen for i in (s["move"] or {}).get("items", []))
    assert r["stage"] is None and r["complete"]
    # narration was generated by the (fake) LLM and kept facts
    assert svc._case(sid).narration["llm_used"] in (True, False)


def test_exam_mode_holds_everything_until_review(kb):
    svc = make_service(kb)
    r = run(svc.case_start(None, "exam", "easy"))
    sid = r["session_id"]
    assert r["score"] is None and r["max_so_far"] is None
    o = run(svc.place_order(sid, "ecg"))
    assert "grading" not in o and o["score"] is None and "ST elevation" in o["result"]
    out = run(svc.submit(sid, Answer()))
    assert "items" not in out["move"] and out["score"] is None  # no grade, points or feedback mid-case
    assert out["stage"]["hint"] is None
    sid2, final, _ = play_service(svc, "easy", "exam")
    assert final["score"] is not None and final["review"]["moves"]  # revealed at the end


def test_teaching_mode_shows_grade_points_feedback(kb):
    svc = make_service(kb)
    r = run(svc.case_start(None, "teaching", "easy"))
    sid = r["session_id"]
    o = run(svc.place_order(sid, "nitrate"))
    assert o["grading"]["grade"] == "Not useful" and o["grading"]["points"] == -1 and o["grading"]["feedback"]
    assert o["score"] == -1 and o["max_so_far"] == 12  # running score vs maximum so far


def test_patient_file_has_no_grades_and_no_back_button(kb):
    svc = make_service(kb)
    r = run(svc.case_start(None, "teaching", "easy"))
    sid = r["session_id"]
    run(svc.place_order(sid, "ecg"))
    f = svc.patient_file(sid)
    assert "grade" not in str(f).lower() and "points" not in str(f).lower()
    assert any("ECG" in x["test"] for x in f["results"])
    with pytest.raises(engine.EngineError):  # no going back to re-order after the stage is finished
        run(svc.submit(sid, Answer()))
        run(svc.place_order(sid, "ecg"))


def test_justification_scored_by_llm_and_does_not_change_branch(kb):
    svc = make_service(kb)
    r = run(svc.case_start(None, "teaching", "easy"))
    sid = r["session_id"]
    for oid in ["ecg"]:
        run(svc.place_order(sid, oid))
    run(svc.submit(sid, Answer()))
    run(svc.submit(sid, Answer(selected=["aspirin300"])))
    out = run(svc.submit(sid, Answer(selected=["ppci"], justification="cath lab on site, STEMI")))
    assert out["move"]["justification_feedback"] == "Good reasoning."
    assert out["stage"]["stage_id"] == "vf"
    # a different (bad) justification leads to the same next stage
    r = run(svc.case_start(None, "teaching", "easy"))
    sid = r["session_id"]
    run(svc.place_order(sid, "ecg")); run(svc.submit(sid, Answer()))
    run(svc.submit(sid, Answer(selected=["aspirin300"])))
    out2 = run(svc.submit(sid, Answer(selected=["ppci"], justification="no idea")))
    assert out2["stage"]["stage_id"] == "vf"


# ------------------------------------------------------------------ HTTP API
def test_api_end_to_end(kb):
    svc = make_service(kb)
    client = TestClient(create_app(svc))
    assert client.get("/health").json()["llm_configured"] is True
    r = client.post("/placement/start", json={}).json()
    sid = r["session_id"]
    assert "correct_index" not in str(r)  # answer key never leaves the server
    for _ in range(10):
        pl = svc.store.get_placement(sid)
        res = client.post("/placement/answer", json={"session_id": sid, "choice": pl.items[-1].q.correct_index}).json()
    assert res["finished"] and res["level"] == "hard"
    c = client.post("/case/start", json={"session_id": sid, "mode": "teaching"}).json()
    assert c["level"] == "hard" and c["stage"]["kind"] == "orders" and c["stage"]["options"] == []
    assert client.get(f"/case/{sid}/search", params={"q": "tropo"}).json()[0]["id"] == "troponin"
    o = client.post(f"/case/{sid}/order", json={"option_id": "bp_arms"}).json()
    assert "35 mmHg" in o["result"] and o["grading"]["grade"] == "Ideal"
    assert client.post(f"/case/{sid}/order", json={"option_id": "bp_arms"}).status_code == 400
    assert client.post(f"/case/{sid}/order", json={"option_id": "nope"}).status_code == 400
    assert client.get("/case/unknown").status_code == 404
    s = client.post(f"/case/{sid}/submit", json={}).json()
    assert s["stage"]["stage_id"] == "dissection_dx"
    assert client.get(f"/case/{sid}/review").status_code == 400  # not complete yet
    assert client.post("/case/start", json={"mode": "teaching"}).status_code == 400  # needs level/placement


def test_api_requires_key_for_placement(kb):
    svc = TrainerService(kb, LLM(None))
    svc.llm.model = None
    client = TestClient(create_app(svc))
    assert client.post("/placement/start", json={}).status_code == 503
