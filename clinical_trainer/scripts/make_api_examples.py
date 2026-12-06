"""Play the whole API once with the fake model and save real responses to docs/api-examples.json.

    python -m scripts.make_api_examples
Used to write docs/API_FOR_FRONTEND.md. Offline and free (fake LLM, hash embedder, temporary database).
"""
from __future__ import annotations

import json
import random
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.backend.config import BackendSettings
from app.backend.db import make_engine, make_session_factory
from app.backend.llm_setup import build_backend_llm
from app.backend.main import create_backend_app
from app.backend.migrate import upgrade_head
from app.backend.store import SqlStore
from app.case_data import CASE1
from app.config import ROOT
from app.rag import HashEmbedding, KnowledgeBase
from app.service import TrainerService
from tests.helpers import ideal_answer


def main() -> None:
    random.seed(7)
    tmp = Path(tempfile.mkdtemp())
    url = f"sqlite:///{(tmp / 'ex.db').as_posix()}"
    upgrade_head(url)
    sf = make_session_factory(make_engine(url))
    kb = KnowledgeBase(tmp / "chroma", HashEmbedding())
    kb.ingest()
    svc = TrainerService(kb, build_backend_llm(sf, fake=True), store=SqlStore(sf))
    c = TestClient(create_backend_app(svc, sf, BackendSettings(auto_migrate=False, fake_llm=True)))
    ex: dict[str, object] = {}

    def keep(name, resp):
        ex[name] = {"status": resp.status_code, "body": resp.json()}
        return resp.json()

    keep("register", c.post("/auth/register", json={"email": "sara@example.com", "password": "password123",
                                                    "name": "Sara Ali", "doctor_gender": "female"}))
    keep("register_duplicate", c.post("/auth/register", json={"email": "sara@example.com", "password": "password123",
                                                              "name": "Sara", "doctor_gender": "female"}))
    keep("validation_error", c.post("/auth/register", json={"email": "sara", "password": "x", "name": "",
                                                            "doctor_gender": "other"}))
    keep("logout", c.post("/auth/logout"))
    keep("not_logged_in", c.get("/auth/me"))
    keep("login_wrong", c.post("/auth/login", json={"email": "sara@example.com", "password": "nope"}))
    keep("login", c.post("/auth/login", json={"email": "sara@example.com", "password": "password123"}))
    keep("me", c.get("/auth/me"))
    keep("health", c.get("/health"))

    # placement: answer wrong every time -> easy level (the longest case path)
    r = keep("placement_start", c.post("/placement/start", json={}))
    pid = r["session_id"]
    for i in range(10):
        key = svc.store.get_placement(pid).items[-1].q.correct_index
        resp = c.post("/placement/answer", json={"session_id": pid, "choice": (key + (i % 2 == 0)) % 4})
        if i == 0:
            keep("placement_answer_next", resp)
    keep("placement_answer_finished", resp)

    # teaching case along the ideal path, keeping one example per stage kind
    r = keep("case_start_teaching", c.post("/case/start", json={"placement_id": pid, "mode": "teaching"}))
    sid = r["session_id"]
    keep("search_empty_result", c.get(f"/case/{sid}/search", params={"q": "zz"}))
    keep("search", c.get(f"/case/{sid}/search", params={"q": "tro"}))
    keep("order_teaching", c.post(f"/case/{sid}/order", json={"option_id": "troponin"}))
    keep("order_error_repeat", c.post(f"/case/{sid}/order", json={"option_id": "troponin"}))
    keep("patient_file", c.get(f"/case/{sid}/patient-file"))
    seen: set[str] = set()
    while not r.get("complete"):
        cs = svc.store.get_case(sid)
        st = CASE1.stages[cs.stage_id]
        ans = ideal_answer(cs)
        body: dict = {"selected": ans.selected}
        if st.kind == "orders":
            for oid in ans.selected:
                if oid not in cs.stage_orders:
                    c.post(f"/case/{sid}/order", json={"option_id": oid})
            body = {"selected": []}
        if st.justification:
            body["justification"] = "Primary PCI is available on site within 120 minutes, so it beats lysis."
        resp = c.post(f"/case/{sid}/submit", json=body)
        r = resp.json()
        name = f"submit_after_{st.kind}" + ("_with_justification" if st.justification else "")
        if name not in seen:
            seen.add(name)
            keep(name, resp)
            ex[name]["request"] = body
        nxt = (r.get("stage") or {}).get("kind")
        if nxt and f"stage_{nxt}" not in ex:
            ex[f"stage_{nxt}"] = r["stage"]
    keep("submit_final_teaching", resp)
    keep("review", c.get(f"/case/{sid}/review"))
    keep("resume_finished_error", c.post(f"/case/{sid}/resume"))

    # exam case: two moves, then leave it unfinished
    r = keep("case_start_exam", c.post("/case/start", json={"level": "medium", "mode": "exam", "hidden_stroke": False}))
    eid = r["session_id"]
    keep("order_exam", c.post(f"/case/{eid}/order", json={"option_id": "ecg"}))
    keep("submit_exam", c.post(f"/case/{eid}/submit", json={"selected": []}))
    keep("resume", c.post(f"/case/{eid}/resume"))
    keep("get_case", c.get(f"/case/{eid}"))
    keep("review_not_ready", c.get(f"/case/{eid}/review"))
    other = TestClient(c.app)
    other.post("/auth/register", json={"email": "omar@example.com", "password": "password123", "name": "Omar",
                                       "doctor_gender": "male"})
    keep("other_users_session", other.get(f"/case/{eid}"))
    keep("me_sessions", c.get("/me/sessions"))
    keep("me_history", c.get("/me/history"))

    out = ROOT / "docs" / "api-examples.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(ex, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(ex)} examples)")


if __name__ == "__main__":
    main()
