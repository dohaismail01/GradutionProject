import pytest

from app import engine
from app.case_data import CASE1, review_flags
from app.models import Answer, CaseState
from tests.helpers import ideal_answer, play_ideal


def start(level="easy", **kw):
    return engine.new_case(CASE1, level, "teaching", **kw)


def test_case_spec_is_consistent():
    # every option cites a lecture and every stage is reachable from the start
    reach, todo = set(), [CASE1.start_stage]
    while todo:
        s = todo.pop()
        if s in reach:
            continue
        reach.add(s)
        todo += [r.goto for r in CASE1.stages[s].routes if r.goto != "END"]
    assert reach == set(CASE1.stages)
    assert all(o.anchor for s in CASE1.stages.values() for o in s.options)
    assert len(CASE1.stages["triage"].options) in range(20, 31)  # search box over 20-30 options


@pytest.mark.parametrize("level,hs", [("easy", None), ("medium", False), ("medium", True), ("hard", None)])
def test_ideal_path_scores_full_marks(level, hs):
    s = play_ideal(level, hs)
    assert s.status == "complete"
    assert s.score == s.max_so_far > 0


def test_points_table_and_missed_ideal():
    s = start()
    _, shown = engine.place_order(s, CASE1, "ecg")  # ideal +3
    engine.place_order(s, CASE1, "nitrate")  # not useful -1
    engine.place_order(s, CASE1, "stress_ecg")  # harmful -3
    engine.place_order(s, CASE1, "bp_arms")  # acceptable +1 in the standard version
    assert s.score == 3 - 1 - 3 + 1
    move, nxt = engine.finish_stage(s, CASE1)
    # ideal items missed: pain_history, troponin, monitor -> -1 each
    assert [i.kind for i in move.items].count("missed") == 3
    assert s.score == 0 - 3
    assert nxt == "loading"


def test_no_shotgun_ordering():
    s = start()
    assert engine.search_orders(s, CASE1, "") == []  # no visible list
    assert engine.search_orders(s, CASE1, "x") == []
    assert any(o.id == "troponin" for o in engine.search_orders(s, CASE1, "tropo"))
    engine.place_order(s, CASE1, "ecg")
    with pytest.raises(engine.EngineError):
        engine.place_order(s, CASE1, "ecg")  # one at a time, no repeats
    ids = [o.id for o in CASE1.stages["triage"].options if o.id != "ecg"]
    for oid in ids[:7]:
        engine.place_order(s, CASE1, oid)
    with pytest.raises(engine.EngineError):
        engine.place_order(s, CASE1, ids[7])  # budget (8) used up


def test_late_ecg_is_downgraded():
    s = start()
    engine.place_order(s, CASE1, "ct_coronary")  # 30 min lost
    item, _ = engine.place_order(s, CASE1, "ecg")
    assert item.grade == "acceptable" and item.ideal_better


def test_troponin_result_is_delayed():
    s = start()
    engine.place_order(s, CASE1, "troponin")
    assert engine.patient_file(s)["results"][0]["status"] == "pending"
    s.clock_min += 60
    assert engine.patient_file(s)["results"][0]["status"] == "resulted"


def _go_to(s, stage_id):
    """Fast-forward through triage to a given stage with minimal actions."""
    engine.place_order(s, CASE1, "ecg")
    engine.finish_stage(s, CASE1)
    assert s.stage_id == "loading"
    if stage_id == "loading":
        return
    engine.finish_stage(s, CASE1, Answer(selected=["aspirin300", "clopidogrel600", "ufh"]))
    assert s.stage_id == "reperf"


def grade_of(s, stage, oid):
    st = CASE1.stages[stage]
    o = next(o for o in st.options if o.id == oid)
    return engine.resolve_outcome(o, s).grade


def test_reperfusion_grades_by_setting():
    easy, dist, dist_stroke = start("easy"), start("medium", hidden_stroke=False), start("medium", hidden_stroke=True)
    assert grade_of(easy, "reperf", "ppci") == "ideal" and grade_of(easy, "reperf", "lysis") == "acceptable"
    assert grade_of(dist, "reperf", "ppci") == "not_useful" and grade_of(dist, "reperf", "lysis") == "ideal"
    assert grade_of(dist_stroke, "reperf", "ppci") == "ideal" and grade_of(dist_stroke, "reperf", "lysis") == "harmful"
    assert grade_of(easy, "reperf", "wait_trop") == "harmful"
    # dissection trap only on the hard level
    hard = start("hard")
    assert grade_of(hard, "reperf", "ppci") == "harmful" and grade_of(hard, "reperf", "lysis") == "harmful"
    assert grade_of(easy, "reperf", "ct_first") == "not_useful" and grade_of(hard, "reperf", "ct_first") == "ideal"


def test_dr_mohamed_decisions():
    dist = start("medium", hidden_stroke=False)
    assert grade_of(dist, "loading", "ticagrelor180") == "not_useful"  # ticagrelor with lysis
    assert grade_of(dist, "loading", "clopidogrel600") == "ideal"
    easy = start("easy")
    assert grade_of(easy, "discharge", "dc_icd") == "not_useful"  # ICD after early VF in STEMI
    assert grade_of(easy, "discharge", "dc_hfmref") == "not_useful"
    assert "ESC 2026" in next(o for o in CASE1.stages["discharge"].options if o.id == "dc_sglt2").outcomes[-1].feedback


def test_group_duplicates_are_penalised_not_double_rewarded():
    s = start("easy")
    _go_to(s, "loading")
    move, _ = engine.finish_stage(s, CASE1, Answer(selected=["aspirin300", "clopidogrel600", "ticagrelor180", "ufh", "enoxaparin"]))
    grades = {i.option_id: i.grade for i in move.items}
    assert grades["clopidogrel600"] == "ideal" and grades["ticagrelor180"] == "not_useful"
    assert grades["ufh"] == "ideal" and grades["enoxaparin"] == "not_useful"
    assert move.max_points == 9  # aspirin + one P2Y12 + one anticoagulant


def test_consequences_not_game_over_ich():
    s = start("medium", hidden_stroke=True)
    _go_to(s, "reperf")
    move, nxt = engine.finish_stage(s, CASE1, Answer(selected=["lysis"]))
    assert move.items[0].grade == "harmful" and "stroke" in move.items[0].feedback.lower()
    assert nxt == "ich" and s.status == "active"  # a complication to manage, not Game Over
    assert s.vitals  # state still consistent
    engine.finish_stage(s, CASE1, Answer(selected=["ich_stop", "ich_icu"]))
    assert s.status == "complete" and "haemorrhage" in s.outcome_summary


def test_hard_trap_route_via_loading():
    s = start("hard")
    engine.place_order(s, CASE1, "ecg")
    engine.finish_stage(s, CASE1)
    move, nxt = engine.finish_stage(s, CASE1, Answer(selected=["aspirin300"]))
    assert nxt == "tamponade"
    v = engine.current_vitals(s)
    assert v["sys"] == 70 and v["hr"] == 128 and v["dia"] == 40
    move, nxt = engine.finish_stage(s, CASE1, Answer(selected=["tp_echo", "tp_surg"]))
    assert nxt is None and s.status == "complete"
    assert "tamponade" in s.outcome_summary


def test_vf_grading_and_shocks():
    s = start("easy")
    _go_to(s, "reperf")
    engine.finish_stage(s, CASE1, Answer(selected=["ppci"]))
    assert s.stage_id == "vf"
    assert engine.current_vitals(s)["rhythm"] == "VF"
    move, nxt = engine.finish_stage(s, CASE1, Answer(selected=["vf_sync"]))
    assert move.items[0].grade == "harmful" and s.flags["shocks"] == 3  # delay costs shocks
    assert nxt == "ward"


def test_day3_rules_and_rank():
    s = start("medium", hidden_stroke=False)
    s.stage_id = "day3"
    engine.enter_stage(s, CASE1)
    assert engine.current_vitals(s)["sys"] == 85
    move, _ = engine.finish_stage(s, CASE1, Answer(selected=["d3_vasodil", "d3_nor"]))
    g = {i.option_id: i.grade for i in move.items if i.kind == "chosen"}
    assert g["d3_vasodil"] == "harmful"  # vasodilators only once SBP > 90
    assert s.stage_id == "day3_rank"
    with pytest.raises(engine.EngineError):
        engine.finish_stage(s, CASE1, Answer(selected=["r_o2"]))  # must rank every item
    ideal = CASE1.stages["day3_rank"].rank_ideal
    mv, _ = engine.finish_stage(s, CASE1, Answer(selected=ideal))
    assert mv.items[0].grade == "ideal"
    s2 = start("easy")
    s2.stage_id = "day3_rank"
    engine.enter_stage(s2, CASE1)
    swapped = list(ideal)
    swapped[0], swapped[1] = swapped[1], swapped[0]
    assert engine.finish_stage(s2, CASE1, Answer(selected=swapped))[0].items[0].grade == "acceptable"


def test_adaptive_day3():
    # a strong easy-level student gets the extra challenge; a weak one on time does not
    strong = play_ideal("easy")
    assert "day3" in [m.stage_id for m in strong.history]
    s = start("easy")
    engine.place_order(s, CASE1, "ecg"); engine.finish_stage(s, CASE1)
    engine.finish_stage(s, CASE1, Answer(selected=["aspirin75"]))  # poor load
    engine.finish_stage(s, CASE1, Answer(selected=["ppci"]))
    engine.finish_stage(s, CASE1, Answer(selected=["vf_defib"]))
    _, nxt = engine.finish_stage(s, CASE1, Answer(selected=["w_bb"]))
    assert nxt == "discharge"


def test_late_reperfusion_forces_day3():
    s = start("easy")
    for oid in ["ct_coronary", "ct_aorta", "cmr"]:  # burn >60 min
        engine.place_order(s, CASE1, oid)
    engine.finish_stage(s, CASE1)
    engine.finish_stage(s, CASE1, Answer(selected=["aspirin75"]))
    engine.finish_stage(s, CASE1, Answer(selected=["ppci"]))
    assert s.flags["late_reperf"] is True


def test_state_roundtrips_as_json():
    s = play_ideal("medium", True)
    s2 = CaseState.model_validate_json(s.model_dump_json())
    assert s2 == s


def test_vitals_change_while_time_passes():
    from app.models import Effects

    s = start("easy")
    engine._apply_effects(s, Effects(vitals={"hr": 72}, settle_min=20), 0)
    assert engine.current_vitals(s)["hr"] == 92
    s.clock_min = 10
    assert engine.current_vitals(s)["hr"] == 82  # halfway
    assert engine.vitals_view(s).trend["hr"] == "down"  # still moving
    s.clock_min = 25
    assert engine.current_vitals(s)["hr"] == 72
    assert engine.vitals_view(s).trend["hr"] == "steady"


def test_review_flags_listed():
    flagged = review_flags()
    assert any(sid == "ich" for sid, _, _ in flagged)
    assert len(flagged) < 25


# --------------------------------------------------------------------------- reasons for the ideal path
def _to_stage(state, stage_id):
    """Play ideally until this stage is open."""
    for _ in range(40):
        if state.stage_id == stage_id:
            return state
        st = CASE1.stages[state.stage_id]
        ans = ideal_answer(state)
        if st.kind == "orders":
            for oid in ans.selected:
                engine.place_order(state, CASE1, oid)
            engine.finish_stage(state, CASE1)
        else:
            engine.finish_stage(state, CASE1, ans)
    raise AssertionError(f"never reached {stage_id}")


@pytest.mark.parametrize("level,hs", [("easy", None), ("medium", False), ("medium", True), ("hard", None)])
def test_every_ideal_line_has_its_reason(level, hs):
    for m in engine.final_review(play_ideal(level, hs))["moves"]:
        if m["ideal_path"] and not m["ideal_path"][0].startswith("1. "):  # ranking stages show the order instead
            assert [r["label"] for r in m["ideal_reasons"]] == m["ideal_path"]
            assert all(r["why"] for r in m["ideal_reasons"])


def _choose_wrong(s):
    """Pick a wrong answer at a single-choice stage: the ideal reason must still be there, in the authored words."""
    opts = engine.available_options(CASE1.stages[s.stage_id], s)
    ideal = [engine.resolve_outcome(o, s).feedback for o in opts if engine.resolve_outcome(o, s).grade == "ideal"]
    wrong = next(o for o in opts if engine.resolve_outcome(o, s).grade != "ideal")
    move, _ = engine.finish_stage(s, CASE1, Answer(selected=[wrong.id]))
    assert ideal and [r.label for r in move.ideal_reasons] == move.ideal_labels
    assert all(fb in move.ideal_reasons[0].why for fb in ideal)


@pytest.mark.parametrize("level,hs", [("easy", None), ("medium", False), ("medium", True)])
@pytest.mark.parametrize("stage_id", ["reperf", "vf"])
def test_wrong_single_choice_still_gets_the_ideal_reason(level, hs, stage_id):
    _choose_wrong(_to_stage(start(level, hidden_stroke=hs), stage_id))


def test_wrong_choice_in_the_dissection_stage_gets_the_ideal_reason():
    s = start("hard")
    hint = next(o for o in engine.available_options(CASE1.stages["triage"], s)
                if engine.resolve_outcome(o, s).effects.flags.get("dissection_suspected")
                and not engine.resolve_outcome(o, s).effects.flags.get("dissection_confirmed"))
    engine.place_order(s, CASE1, hint.id)
    engine.finish_stage(s, CASE1)
    assert s.stage_id == "dissection_dx"
    _choose_wrong(s)


def test_cases_saved_before_the_reasons_still_open():
    old = play_ideal("easy").model_dump()
    old.pop("stage_ideal_reasons")
    for m in old["history"]:
        m.pop("ideal_reasons")
    assert all(m["ideal_reasons"] == [] for m in engine.final_review(CaseState.model_validate(old))["moves"])
