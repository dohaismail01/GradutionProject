"""Test helpers: auto-play the case engine along the ideal (or a custom) path."""
from __future__ import annotations

from app import engine
from app.case_data import CASE1
from app.models import Answer


def ideal_answer(state, case=CASE1):
    st = case.stages[state.stage_id]
    if st.kind == "rank":
        return Answer(selected=list(st.rank_ideal))
    ids = []
    for slot in state.stage_slots:
        ids.append(slot[0])
    if st.kind == "single":
        for o in engine.available_options(st, state):
            if engine.resolve_outcome(o, state).grade == "ideal":
                return Answer(selected=[o.id])
    return Answer(selected=ids)


def play_ideal(level, hidden_stroke=None, mode="teaching", case=CASE1):
    state = engine.new_case(case, level, mode, hidden_stroke=hidden_stroke)
    guard = 0
    while state.status == "active":
        guard += 1
        assert guard < 40
        st = case.stages[state.stage_id]
        ans = ideal_answer(state, case)
        if st.kind == "orders":
            for oid in ans.selected:
                engine.place_order(state, case, oid)
            engine.finish_stage(state, case)
        else:
            engine.finish_stage(state, case, ans)
    return state
