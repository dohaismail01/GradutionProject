"""Clinical audit corrections (A1-A4) and scoring fixes from the scoring design (paths A-G)."""
import pytest

from app import engine
from app.case_data import CASE1
from app.models import Answer
from tests.helpers import ideal_answer, play_ideal


def start(level="easy", **kw):
    return engine.new_case(CASE1, level, "teaching", **kw)


def grade_of(s, stage, oid):
    o = next(o for o in CASE1.stages[stage].options if o.id == oid)
    return engine.resolve_outcome(o, s).grade


def opt(stage, oid):
    return next(o for o in CASE1.stages[stage].options if o.id == oid)


def orders(s, ids):
    for oid in ids:
        engine.place_order(s, CASE1, oid)
    return engine.finish_stage(s, CASE1)


def submit(s, ids=()):
    return engine.finish_stage(s, CASE1, Answer(selected=list(ids)))


def ideal_now(s):
    return ideal_answer(s).selected


def finish_ideally(s):
    while s.status == "active":
        st = CASE1.stages[s.stage_id]
        if st.kind == "orders":
            orders(s, ideal_now(s))
        else:
            submit(s, ideal_now(s))
    return s


# =========================================================================== A1 aspirin
def test_aspirin_loading_dose_is_four_tablets():
    assert "4 x 75 mg" in opt("loading", "aspirin300").label
    assert "1 tablet" in opt("loading", "aspirin75").label
    s = start()
    assert grade_of(s, "loading", "aspirin75") == "not_useful"
    assert "maintenance" in engine.resolve_outcome(opt("loading", "aspirin75"), s).feedback


def test_aspirin75_costs_two_marks():  # path C: 64 / 69
    s = start("easy")
    orders(s, ideal_now(s))
    sel = [x if x != "aspirin300" else "aspirin75" for x in ideal_now(s)]
    move, _ = submit(s, sel)
    assert move.points == move.max_points - 3 - 1 - 1  # +3 not earned, -1 chosen, -1 missed


# =========================================================================== A3 / A4 lysis doses
def test_lysis_path_doses():
    lysis = start("medium", hidden_stroke=False)
    assert grade_of(lysis, "loading", "clopidogrel300") == "ideal"
    assert grade_of(lysis, "loading", "clopidogrel600") == "not_useful"
    assert grade_of(lysis, "loading", "ufh_lysis") == "ideal"
    assert grade_of(lysis, "loading", "enox_lysis") == "ideal"
    assert grade_of(lysis, "loading", "ufh") == "not_useful"
    assert grade_of(lysis, "loading", "enoxaparin") == "not_useful"


@pytest.mark.parametrize("level,hs", [("easy", None), ("medium", True)])
def test_pci_path_doses(level, hs):
    s = start(level, hidden_stroke=hs)  # medium + stroke -> transfer for PCI
    assert grade_of(s, "loading", "clopidogrel600") == "ideal"
    assert grade_of(s, "loading", "clopidogrel300") == "not_useful"
    assert grade_of(s, "loading", "ufh") == "ideal" and grade_of(s, "loading", "ufh_lysis") == "not_useful"
    assert grade_of(s, "loading", "enoxaparin") == "ideal" and grade_of(s, "loading", "enox_lysis") == "not_useful"


def test_all_antithrombotics_harmful_in_dissection():
    s = start("hard")
    for oid in ["clopidogrel300", "ufh_lysis", "enox_lysis"]:
        assert grade_of(s, "loading", oid) == "harmful"


def test_wrong_dose_first_does_not_cancel_right_dose():
    s = start("medium", hidden_stroke=False)
    orders(s, ideal_now(s))
    move, _ = submit(s, ["aspirin300", "clopidogrel600", "clopidogrel300", "ufh_lysis"])
    g = {i.option_id: i.grade for i in move.items}
    assert g["clopidogrel600"] == "not_useful" and g["clopidogrel300"] == "ideal"
    assert move.points == 3 + 3 + 3 - 1


# =========================================================================== A2 after fibrinolysis
def test_successful_lysis_goes_to_transfer_for_angiography():
    s = start("medium", hidden_stroke=False)
    orders(s, ideal_now(s))
    submit(s, ideal_now(s))
    _, nxt = submit(s, ["lysis"])
    assert nxt == "post_lysis"
    assert grade_of(s, "post_lysis", "pl_angio") == "ideal"
    assert grade_of(s, "post_lysis", "pl_medical") == "harmful"
    assert grade_of(s, "post_lysis", "pl_relysis") == "harmful"
    _, nxt = submit(s, ["pl_angio"])
    assert nxt == "vf"
    finish_ideally(s)
    assert "angiography" in s.outcome_summary


def test_medical_therapy_after_lysis_has_a_consequence():
    s = start("medium", hidden_stroke=False)
    orders(s, ideal_now(s))
    submit(s, ideal_now(s))
    submit(s, ["lysis"])
    move, _ = submit(s, ["pl_medical"])
    assert move.points == -3 and "re-infarction" in move.consequence


def test_failed_lysis_needs_rescue_pci():
    s = start("medium", hidden_stroke=False, lysis_fails=True)
    orders(s, ideal_now(s))
    submit(s, ideal_now(s))
    move, _ = submit(s, ["lysis"])
    assert move.items[0].grade == "ideal"  # the decision to lyse was right
    assert "less than half" in engine.stage_text(CASE1.stages["post_lysis"], s)
    assert grade_of(s, "post_lysis", "pl_rescue") == "ideal"
    assert grade_of(s, "post_lysis", "pl_angio") == "not_useful"


def test_lysis_never_fails_unless_asked():
    assert start("medium", hidden_stroke=False).flags["lysis_failed"] is False
    assert start("easy", lysis_fails=True).flags["lysis_failed"] is False  # only the district level


@pytest.mark.parametrize("hs", [False, True])
def test_medium_ideal_paths(hs):
    s = play_ideal("medium", hs)
    assert s.score == s.max_so_far
    played = [m.stage_id for m in s.history]
    assert ("post_lysis" in played) is (not hs)


# =========================================================================== scoring: paths from the design doc
def test_path_a_ideal_easy():
    s = play_ideal("easy")
    assert (s.score, s.max_so_far) == (69, 69)


def test_path_b_extra_acceptables_are_capped():  # was 76 / 69
    s = start("easy")
    triage_ideal = ideal_now(s)
    extras = ["bp_arms", "cxr", "echo", "iv_bloods"]
    budget = CASE1.stages["triage"].budget
    move, _ = orders(s, triage_ideal + extras[: budget - len(triage_ideal)])
    assert move.points == move.max_points and move.capped_points > 0
    move, _ = submit(s, ideal_now(s) + ["bb_iv", "statin", "acei_now"])
    assert move.points == move.max_points and move.capped_points == 3
    finish_ideally(s)
    assert (s.score, s.max_so_far) == (69, 69)
    review = engine.final_review(s)
    assert review["percent"] == 100


def test_path_e_retry_counts_once_and_is_delayed():  # was 66 / 72
    s = start("easy")
    orders(s, ideal_now(s))
    submit(s, ideal_now(s))
    move, nxt = submit(s, ["medical_only"])
    assert nxt == "reperf" and move.points == -3 and move.max_points == 3
    move, nxt = submit(s, ["ppci"])
    assert move.max_points == 0  # no second maximum
    assert move.items[0].delayed and move.items[0].points == 1
    assert nxt == "vf"
    finish_ideally(s)
    assert (s.score, s.max_so_far) == (64, 69)


def test_path_f_lysis_after_unscreened_stroke():  # was 23 / 33 (70%)
    s = start("medium", hidden_stroke=True)
    orders(s, [x for x in ideal_now(s) if x != "lysis_screen"])
    submit(s, ideal_now(s))
    _, nxt = submit(s, ["lysis"])
    assert nxt == "ich"
    forfeited = [m for m in s.history if m.role == "forfeited"]
    assert [m.stage_id for m in forfeited] == ["ward"] and forfeited[0].max_points == 12
    assert "Fibrinolysis" in forfeited[0].caused_by
    move, nxt = submit(s, ["ich_stop", "ich_icu"])
    assert move.points == 0 and move.max_points == 0  # rescue care earns nothing
    assert all(i.grade == "ideal" for i in move.items)  # but is still shown as right
    assert nxt == "discharge_other"
    submit(s)
    assert s.status == "complete"
    assert (s.score, s.max_so_far) == (17, 39)
    assert "Day-3" not in s.outcome_summary  # day 3 never happened


def test_path_g_missed_dissection():  # was 3 / 27
    s = start("hard")
    orders(s, ["ecg", "troponin", "monitor", "iv_bloods"])
    _, nxt = submit(s, ["aspirin300", "clopidogrel600", "ufh"])
    assert nxt == "tamponade"
    assert [m.stage_id for m in s.history if m.role == "forfeited"] == ["dissection_mgmt"]
    submit(s, ["tp_echo", "tp_surg"])
    submit(s)
    assert s.status == "complete"
    assert (s.score, s.max_so_far) == (-3, 27)


def test_rescue_mistakes_still_cost():
    s = start("medium", hidden_stroke=True)
    orders(s, ideal_now(s))
    submit(s, ideal_now(s))
    submit(s, ["lysis"])
    before = s.score
    move, _ = submit(s, ["ich_heparin"])
    assert move.points == -3 - 1 - 1  # harmful choice and two missed ideal actions
    assert s.score == before + move.points


@pytest.mark.parametrize("level,hs", [("easy", None), ("medium", False), ("medium", True), ("hard", None)])
def test_losses_add_up(level, hs):
    s = play_ideal(level, hs)
    assert sum(m.points for m in s.history) == s.score
    assert sum(m.max_points for m in s.history) == s.max_so_far


# =========================================================================== discharge on every path
def test_end_only_after_discharge():
    for st in CASE1.stages.values():
        for r in st.routes:
            if r.goto == "END":
                assert st.id in ("discharge", "discharge_other"), st.id


def test_outcome_summary_lists_only_events_that_happened():
    s = start("easy")
    orders(s, ideal_now(s))
    submit(s, ["aspirin75"])  # weak student: no day-3 challenge
    submit(s, ["ppci"])
    submit(s, ["vf_defib"])
    submit(s, ["w_bb"])
    submit(s, ideal_now(s))
    assert "day3" not in [m.stage_id for m in s.history]
    assert "Day-3" not in s.outcome_summary
