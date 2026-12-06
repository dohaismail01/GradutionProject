"""Backend API tests (offline: fake LLM, hash embedder, temporary SQLite database)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.backend.config import BackendSettings
from app.backend.db import CaseSession, Event, LLMCall, make_engine, make_session_factory
from app.backend.llm_setup import build_backend_llm
from app.backend.main import create_backend_app
from app.backend.migrate import upgrade_head
from app.backend.store import SqlStore
from app.case_data import CASE1
from app.service import TrainerService
from tests.helpers import ideal_answer

PASSWORD = "correct horse 42"


def build(kb, url):
    """A fresh app on the given database: like starting the server again."""
    sf = make_session_factory(make_engine(url))
    svc = TrainerService(kb, build_backend_llm(sf, fake=True), store=SqlStore(sf))
    cfg = BackendSettings(auto_migrate=False, fake_llm=True, login_max_failures=3)
    return create_backend_app(svc, sf, cfg), svc, sf


@pytest.fixture
def db_url(tmp_path):
    url = f"sqlite:///{(tmp_path / 'app.db').as_posix()}"
    upgrade_head(url)
    return url


@pytest.fixture
def env(kb, db_url):
    app, svc, sf = build(kb, db_url)
    return TestClient(app), svc, sf


def register(client, email="sara@example.com", name="Sara", gender="female"):
    r = client.post("/auth/register", json={"email": email, "password": PASSWORD, "name": name, "doctor_gender": gender})
    assert r.status_code == 201, r.text
    return r.json()


def finish_placement(client, svc, right=True):
    r = client.post("/placement/start", json={})
    assert r.status_code == 200, r.text
    pid = r.json()["session_id"]
    assert "correct_index" not in r.text
    res = None
    for _ in range(10):
        key = svc.store.get_placement(pid).items[-1].q.correct_index
        res = client.post("/placement/answer", json={"session_id": pid, "choice": key if right else (key + 1) % 4})
        assert res.status_code == 200, res.text
    return pid, res.json()


def play_case(client, svc, sid, r, steps=None):
    """Play the ideal path through the HTTP API (stop after `steps` submits if given)."""
    n = 0
    while not r.get("complete"):
        if steps is not None and n >= steps:
            return r
        cs = svc.store.get_case(sid)
        st = CASE1.stages[cs.stage_id]
        ans = ideal_answer(cs)
        body = {"selected": ans.selected}
        if st.kind == "orders":
            for oid in ans.selected:
                o = client.post(f"/case/{sid}/order", json={"option_id": oid})
                assert o.status_code == 200, o.text
            body = {"selected": []}
        if st.justification:
            body["justification"] = "Because the lecture says so."
        resp = client.post(f"/case/{sid}/submit", json=body)
        assert resp.status_code == 200, resp.text
        r = resp.json()
        n += 1
        assert n < 40
    return r


# ------------------------------------------------------------------ accounts
def test_register_login_logout_me(env):
    client, _, _ = env
    assert client.get("/auth/me").status_code == 401
    u = register(client)
    assert u["email"] == "sara@example.com" and u["doctor_gender"] == "female" and "password" not in str(u)
    cookie = client.cookies.get("access_token")
    assert cookie
    assert client.get("/auth/me").json()["name"] == "Sara"
    assert client.post("/auth/register", json={"email": "SARA@example.com", "password": PASSWORD, "name": "x",
                                               "doctor_gender": "female"}).status_code == 409
    assert client.post("/auth/register", json={"email": "bad", "password": PASSWORD, "name": "x",
                                               "doctor_gender": "female"}).status_code == 422
    assert client.post("/auth/register", json={"email": "a@b.co", "password": "short", "name": "x",
                                               "doctor_gender": "male"}).status_code == 422
    out = client.post("/auth/logout")
    assert out.status_code == 200 and "access_token" not in client.cookies
    assert client.get("/auth/me").status_code == 401
    assert client.post("/auth/login", json={"email": "sara@example.com", "password": "wrong-password"}).status_code == 401
    r = client.post("/auth/login", json={"email": " Sara@Example.com ", "password": PASSWORD})
    assert r.status_code == 200 and client.get("/auth/me").status_code == 200


def test_login_cookie_flags_and_rate_limit(env):
    client, _, _ = env
    register(client)
    client.post("/auth/logout")
    r = client.post("/auth/login", json={"email": "sara@example.com", "password": PASSWORD})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc and "secure" not in sc  # Secure only in production
    for _ in range(3):  # limit is 3 in this test config
        assert client.post("/auth/login", json={"email": "sara@example.com", "password": "nope-nope"}).status_code == 401
    blocked = client.post("/auth/login", json={"email": "sara@example.com", "password": PASSWORD})
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0


def test_secure_cookie_in_production(monkeypatch):
    assert BackendSettings(env="production").cookie_secure is True
    assert BackendSettings(env="development").cookie_secure is False
    with pytest.raises(RuntimeError):
        BackendSettings(env="production", jwt_secret="").secret()


def test_everything_requires_login(env):
    client, _, _ = env
    for method, path in [("post", "/placement/start"), ("post", "/case/start"), ("get", "/case/x"),
                         ("get", "/me/sessions"), ("get", "/me/history"), ("post", "/case/x/resume")]:
        assert getattr(client, method)(path, json={}).status_code == 401 if method == "post" else \
            getattr(client, method)(path).status_code == 401


# ------------------------------------------------------------------ full journey
def test_full_placement_and_case_as_logged_in_user(env):
    client, svc, sf = env
    register(client)
    pid, res = finish_placement(client, svc, right=False)  # easy level: the longest path (with justifications)
    assert res["finished"] and res["level"] == "easy" and len(res["review"]) == 10
    c = client.post("/case/start", json={"placement_id": pid, "mode": "teaching"})
    assert c.status_code == 200, c.text
    c = c.json()
    sid = c["session_id"]
    assert sid != pid and c["level"] == "easy" and c["stage"]["kind"] == "orders" and c["stage"]["options"] == []
    assert client.get(f"/case/{sid}/search", params={"q": "tropo"}).json()[0]["id"] == "troponin"
    final = play_case(client, svc, sid, c)
    assert final["complete"] and final["review"]["percent"] == 100 and final["stage"] is None
    pf = client.get(f"/case/{sid}/patient-file").json()
    assert pf["results"] and "grade" not in str(pf).lower()
    rv = client.get(f"/case/{sid}/review").json()
    assert rv["final_score"] == rv["maximum"] > 0
    # a second case from the same placement does not overwrite the first
    c2 = client.post("/case/start", json={"placement_id": pid, "mode": "exam"}).json()
    assert c2["session_id"] not in (sid, pid) and c2["level"] == "easy" and c2["score"] is None
    with sf() as db:
        assert db.get(CaseSession, sid).status == "finished"
        types = {t for (t,) in db.execute(select(Event.type).where(Event.session_id == sid))}
        assert {"case_start", "case_order", "case_submit", "case_search", "case_review"} <= types
        calls = db.execute(select(LLMCall.call_type, func.count()).group_by(LLMCall.call_type)).all()
        kinds = dict(calls)
        assert kinds["placement"] == 10 and kinds["narrate"] > 0 and kinds["justification"] > 0
        row = db.scalars(select(LLMCall)).first()
        assert row.success and row.latency_ms >= 0 and row.model.startswith("function:fn")


def test_exam_mode_hides_grades_until_the_end(env):
    client, svc, _ = env
    register(client)
    c = client.post("/case/start", json={"mode": "exam", "level": "easy"}).json()
    sid = c["session_id"]
    o = client.post(f"/case/{sid}/order", json={"option_id": "ecg"}).json()
    assert o["grading"] is None and o["score"] is None
    s = client.post(f"/case/{sid}/submit", json={"selected": []}).json()
    assert "items" not in s["move"] and s["move"]["note"] and s["stage"]["hint"] is None
    home = client.get("/me/sessions").json()
    assert home["in_progress"][0]["score"] is None  # not leaked on the home page either
    final = play_case(client, svc, sid, s)
    assert final["score"] is not None and final["review"]["moves"]


def test_case_errors_are_mapped(env):
    client, _, _ = env
    register(client)
    assert client.post("/case/start", json={"mode": "teaching"}).status_code == 400  # no placement, no level
    assert client.post("/case/start", json={"mode": "nope", "level": "easy"}).status_code == 422
    sid = client.post("/case/start", json={"mode": "teaching", "level": "easy"}).json()["session_id"]
    assert client.post(f"/case/{sid}/order", json={"option_id": "nope"}).status_code == 400
    client.post(f"/case/{sid}/order", json={"option_id": "ecg"})
    assert client.post(f"/case/{sid}/order", json={"option_id": "ecg"}).status_code == 400
    assert client.get(f"/case/{sid}/review").status_code == 400
    assert client.get("/case/unknown").status_code == 404
    pid = client.post("/placement/start", json={}).json()["session_id"]
    assert client.post("/case/start", json={"placement_id": pid, "mode": "teaching"}).status_code == 400  # unfinished
    assert client.post("/placement/answer", json={"session_id": pid, "choice": 7}).status_code == 422


# ------------------------------------------------------------------ restart
def test_session_continues_after_restart(kb, db_url):
    app1, svc1, _ = build(kb, db_url)
    c1 = TestClient(app1)
    register(c1)
    pid, _ = finish_placement(c1, svc1, right=False)
    r = c1.post("/case/start", json={"placement_id": pid, "mode": "teaching"}).json()
    sid = r["session_id"]
    r = play_case(c1, svc1, sid, r, steps=2)
    stage_before = r["stage"]["stage_id"]
    score_before = r["score"]

    app2, svc2, _ = build(kb, db_url)  # new process: new engine, store and service; same database
    c2 = TestClient(app2)
    c2.cookies.set("access_token", c1.cookies.get("access_token"))
    resumed = c2.post(f"/case/{sid}/resume")
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["stage"]["stage_id"] == stage_before and resumed.json()["score"] == score_before
    final = play_case(c2, svc2, sid, resumed.json())
    assert final["complete"] and final["review"]["percent"] == 100
    assert c2.get("/me/history").json()["cases"][0]["id"] == sid


# ------------------------------------------------------------------ ownership
def test_other_users_sessions_are_404(kb, db_url):
    app, svc, _ = build(kb, db_url)
    a, b = TestClient(app), TestClient(app)
    register(a, "a@example.com", "A", "male")
    register(b, "b@example.com", "B", "female")
    pid = a.post("/placement/start", json={}).json()["session_id"]
    sid = a.post("/case/start", json={"mode": "teaching", "level": "easy"}).json()["session_id"]
    assert b.post("/placement/answer", json={"session_id": pid, "choice": 0}).status_code == 404
    assert b.post("/case/start", json={"placement_id": pid, "mode": "teaching", "level": "easy"}).status_code == 404
    for method, path, body in [
        ("get", f"/case/{sid}", None), ("post", f"/case/{sid}/resume", None),
        ("get", f"/case/{sid}/search?q=ecg", None), ("post", f"/case/{sid}/order", {"option_id": "ecg"}),
        ("post", f"/case/{sid}/submit", {"selected": []}), ("get", f"/case/{sid}/patient-file", None),
        ("get", f"/case/{sid}/review", None),
    ]:
        resp = b.post(path, json=body or {}) if method == "post" else b.get(path)
        assert resp.status_code == 404, (path, resp.status_code)
    assert b.get("/me/sessions").json() == {"in_progress": [], "finished": []}
    assert a.get(f"/case/{sid}").status_code == 200  # the owner still can


# ------------------------------------------------------------------ home page
def test_home_sessions_history_and_resume(env):
    client, svc, _ = env
    register(client)
    pid, res = finish_placement(client, svc, right=False)
    assert res["level"] == "easy"
    done = client.post("/case/start", json={"placement_id": pid, "mode": "teaching"}).json()
    play_case(client, svc, done["session_id"], done)
    open_ = client.post("/case/start", json={"placement_id": pid, "mode": "exam"}).json()
    half_pid = client.post("/placement/start", json={}).json()["session_id"]

    home = client.get("/me/sessions").json()
    ids_in = [s["id"] for s in home["in_progress"]]
    assert ids_in == [half_pid, open_["session_id"]]  # newest first
    assert home["in_progress"][0]["progress"] == "Question 1 of 10"
    assert home["in_progress"][1]["progress"] == CASE1.stages["triage"].title
    assert {s["id"] for s in home["finished"]} == {pid, done["session_id"]}

    r = client.post(f"/case/{open_['session_id']}/resume")
    assert r.status_code == 200 and r.json()["stage"]["stage_id"] == "triage"
    assert client.post(f"/case/{done['session_id']}/resume").status_code == 400

    hist = client.get("/me/history").json()
    assert [p["id"] for p in hist["placements"]] == [pid] and hist["placements"][0]["level"] == "easy"
    assert hist["placements"][0]["score_percent"] == 0 and len(hist["placements"][0]["weak_topics"]) == 10
    assert [c["id"] for c in hist["cases"]] == [done["session_id"]] and hist["cases"][0]["percent"] == 100


# ------------------------------------------------------------------ system
def test_health_and_cors(env):
    client, _, _ = env
    h = client.get("/health").json()
    assert h["ok"] and h["database"] and h["fake_llm"] and h["llm_configured"] and h["lecture_chunks"] > 0
    pre = client.options("/auth/login", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert pre.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert pre.headers["access-control-allow-credentials"] == "true"
    bad = client.options("/auth/login", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_llm_failures_are_logged(kb, db_url):
    from app.backend.llm_setup import LoggingModel
    from app.llm import LLM
    from tests.fakes import Behaviour, make_fake

    sf = make_session_factory(make_engine(db_url))
    b = Behaviour()
    b.fail = True
    llm = LLM(LoggingModel(make_fake(b), sf), output_mode="prompted")
    svc = TrainerService(kb, llm, store=SqlStore(sf))
    import asyncio

    asyncio.run(svc.case_start("x1", "teaching", "easy"))  # narration fails -> authored text, call logged
    with sf() as db:
        rows = db.scalars(select(LLMCall)).all()
    assert rows and not rows[0].success and "429" in rows[0].error and rows[0].call_type == "narrate"
