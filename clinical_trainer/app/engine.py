"""Deterministic case engine: grading, scoring, clock, vitals, branching.

No LLM in here. Every grade comes from the authored case blueprint (traceable to a lecture),
so the tree stays reviewable by the clinical lead. The LLM only writes narration, the placement
test and scores written justifications (see llm.py / graph.py).
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from .models import (
    GRADE_LABEL,
    MISSED_IDEAL,
    POINTS,
    Answer,
    CaseSpec,
    CaseState,
    GradedItem,
    Move,
    Option,
    OptionView,
    Outcome,
    ResultEntry,
    Stage,
    VitalsTrack,
    VitalsView,
)

LATE_REPERF_MIN = 60  # minutes from arrival to the start of reperfusion after which it counts as late
STROKE_NUMERIC = ("hr", "sys", "dia", "rr", "spo2", "temp")


class EngineError(ValueError):
    """Invalid student action (unknown option, over budget, wrong stage kind...)."""


# =========================================================================== conditions
def cond_match(cond: dict[str, Any], state: CaseState) -> bool:
    for k, v in cond.items():
        if k == "clock_gt":
            if not state.clock_min > v:
                return False
            continue
        if k == "clock_lt":
            if not state.clock_min < v:
                return False
            continue
        cur = state.flags.get(k)
        if isinstance(v, list):
            if cur not in v:
                return False
        elif cur != v:
            return False
    return True


def resolve_outcome(opt: Option, state: CaseState) -> Outcome:
    for o in opt.outcomes:
        if cond_match(o.when, state):
            return o
    return opt.outcomes[-1]  # unreachable: validated default


def available_options(stage: Stage, state: CaseState) -> list[Option]:
    return [o for o in stage.options if cond_match(o.available_when, state)]


def stage_text(stage: Stage, state: CaseState) -> str:
    for t in stage.narrative:
        if cond_match(t.when, state):
            return t.text
    return stage.narrative[-1].text


# =========================================================================== vitals / clock
def _num(x: Any) -> float:
    return float(x)


def current_vitals(state: CaseState) -> dict[str, Any]:
    tr = state.vitals
    frac = 1.0 if tr.settle_min <= 0 else min(1.0, max(0.0, (state.clock_min - tr.t0) / tr.settle_min))
    out: dict[str, Any] = {}
    for k in tr.target:
        a, b = tr.start.get(k, tr.target[k]), tr.target[k]
        if k == "rhythm":
            out[k] = b if frac > 0 else a
        elif k == "temp":
            out[k] = round(_num(a) + (_num(b) - _num(a)) * frac, 1)
        else:
            out[k] = int(round(_num(a) + (_num(b) - _num(a)) * frac))
    return out


def vitals_view(state: CaseState) -> VitalsView:
    cur = current_vitals(state)
    tr = state.vitals
    moving = state.clock_min - tr.t0 < tr.settle_min
    trend = {}
    for k in ("hr", "sys", "rr", "spo2"):
        d = _num(tr.target.get(k, cur[k])) - _num(cur[k])
        trend[k] = "steady" if (not moving or abs(d) < 1) else ("up" if d > 0 else "down")
    return VitalsView(
        hr=cur["hr"],
        bp=f"{cur['sys']}/{cur['dia']}",
        rr=cur["rr"],
        spo2=cur["spo2"],
        temp=cur["temp"],
        rhythm=str(cur["rhythm"]),
        trend=trend,
    )


def clock_label(state: CaseState) -> str:
    total = 3 * 60 + state.clock_min  # arrival 03:00
    return f"{(total // 60) % 24:02d}:{total % 60:02d}"


def day_label(state: CaseState) -> str:
    return f"Day {state.flags.get('day', 0)}" if state.flags.get("day") else "Emergency department"


def _apply_effects(state: CaseState, eff, clock_before: int) -> None:
    if eff.flags:
        newly_reperf = "reperfused" in eff.flags and not state.flags.get("reperfused")
        state.flags.update(eff.flags)
        if newly_reperf:
            state.flags["late_reperf"] = bool(state.flags.get("late_reperf")) or clock_before > LATE_REPERF_MIN
    if eff.vitals:
        cur = current_vitals(state)
        target = dict(cur)
        target.update(eff.vitals)
        instant = eff.settle_min <= 1  # sudden events (VF alarm, shock) show immediately
        state.vitals = VitalsTrack(
            start=target if instant else cur, target=target, t0=clock_before, settle_min=max(1, eff.settle_min)
        )
    if eff.time_min:
        state.clock_min += eff.time_min


# =========================================================================== lifecycle
def new_case(
    case: CaseSpec,
    level: str,
    mode: str = "teaching",
    *,
    hidden_stroke: bool | None = None,
    lysis_fails: bool = False,
    weak_topics: list[str] | None = None,
    session_id: str | None = None,
    rng=None,
) -> CaseState:
    import random

    rng = rng or random.Random()
    variant = "hard" if level == "hard" else "standard"
    setting = "district" if level == "medium" else "pci"
    if hidden_stroke is None:
        hidden_stroke = level == "medium" and rng.random() < 0.5
    flags = {
        "level": level,
        "variant": variant,
        "setting": setting,
        "hidden_stroke": bool(hidden_stroke) if level == "medium" else False,
        "stroke_known": False,
        # failed fibrinolysis (ST resolution below 50% at 90 min) -> rescue PCI branch. Off unless asked for:
        # how often a variant should fail is for Dr. Mohamed to set.
        "lysis_failed": bool(lysis_fails) if level == "medium" else False,
        "after_lysis": None,
        "dissection_suspected": False,
        "dissection_confirmed": False,
        "tamponade_trigger": False,
        "ich_trigger": False,
        "reperfused": None,
        "late_reperf": False,
        "waited": False,
        "day": 0,
        "shocks": 0,
        "accuracy_high": False,
        "day3_trigger": False,
    }
    arrival = dict(case.arrival_vitals)
    st = CaseState(
        session_id=session_id or uuid.uuid4().hex[:12],
        case_id=case.id,
        level=level,  # type: ignore[arg-type]
        mode=mode,  # type: ignore[arg-type]
        flags=flags,
        vitals=VitalsTrack(start=arrival, target=arrival, t0=0, settle_min=1),
        stage_id=case.start_stage,
        weak_topics=weak_topics or [],
    )
    enter_stage(st, case)
    return st


def _ideal_slots(stage: Stage, state: CaseState) -> list[list[Option]]:
    """Ideal 'slots': each ideal option is a slot, options sharing a group form one slot."""
    slots: list[list[Option]] = []
    seen_groups: dict[str, list[Option]] = {}
    for o in available_options(stage, state):
        if resolve_outcome(o, state).grade != "ideal":
            continue
        if o.group:
            if o.group in seen_groups:
                seen_groups[o.group].append(o)
                continue
            seen_groups[o.group] = [o]
            slots.append(seen_groups[o.group])
        else:
            slots.append([o])
    return slots


def _stage_ideal(stage: Stage, state: CaseState) -> tuple[list[list[str]], list[str], int]:
    """Ideal slots, ideal labels and the full maximum of a stage under the current state."""
    if stage.kind in ("orders", "multi"):
        slots = _ideal_slots(stage, state)
        return (
            [[o.id for o in s] for s in slots],
            [" or ".join(o.label for o in s) for s in slots],
            POINTS["ideal"] * len(slots),
        )
    if stage.kind == "rank":
        lab = {o.id: o.label for o in stage.options}
        return [], [f"{i + 1}. {lab[x]}" for i, x in enumerate(stage.rank_ideal)], POINTS["ideal"]
    if stage.kind == "single":
        ideal = [o for o in available_options(stage, state) if resolve_outcome(o, state).grade == "ideal"]
        return [], ([" or ".join(o.label for o in ideal)] if ideal else []), (POINTS["ideal"] if ideal else 0)
    return [], [], 0


def _played(state: CaseState, stage_id: str) -> bool:
    return any(m.stage_id == stage_id and m.role != "forfeited" for m in state.history)


def enter_stage(state: CaseState, case: CaseSpec) -> None:
    stage = case.stages[state.stage_id]
    if stage.on_enter is not None:
        _apply_effects(state, stage.on_enter, state.clock_min)
    state.stage_orders, state.stage_items = [], []
    state.stage_points = 0
    state.stage_clock_start = state.clock_min
    state.narration = {}
    slots, labels, full_max = _stage_ideal(stage, state)
    state.stage_slots, state.stage_ideal_labels = slots, labels
    # A decision point counts once: coming back after a wrong choice adds no second maximum.
    # A rescue stage (caused by the student's own harmful choice) adds nothing to the maximum.
    state.stage_retry = _played(state, stage.id)
    state.stage_cap = full_max
    state.stage_max = 0 if (state.stage_retry or stage.role == "rescue") else full_max
    state.max_so_far += state.stage_max


def _note_flag_causes(state: CaseState, stage: Stage, label: str, grade: str, flags: dict[str, Any]) -> None:
    """Remember which harmful choice first set a flag, so a rescue stage can name its cause."""
    if grade != "harmful":
        return
    for k, v in flags.items():
        if v and k not in state.flag_causes:
            state.flag_causes[k] = f"{stage.title}: {label}"


# =========================================================================== views
def search_orders(state: CaseState, case: CaseSpec, query: str, limit: int = 8) -> list[OptionView]:
    stage = case.stages[state.stage_id]
    if stage.kind != "orders":
        raise EngineError("Search is only available on order stages")
    toks = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) >= 2]
    if not toks:
        return []
    out = []
    for o in available_options(stage, state):
        if o.id in state.stage_orders:
            continue
        hay = f"{o.label} {o.keywords} {o.id}".lower()
        if all(t in hay for t in toks):
            out.append(OptionView(id=o.id, label=o.label))
    return out[:limit]


def budget_left(state: CaseState, case: CaseSpec) -> int | None:
    stage = case.stages[state.stage_id]
    if stage.budget is None:
        return None
    return stage.budget - len(state.stage_orders)


def patient_file(state: CaseState) -> dict[str, Any]:
    """Read-only record of everything seen and done so far. No grades."""
    results = []
    for r in state.results:
        ready = state.clock_min >= r.ready_at
        results.append(
            {
                "test": r.label,
                "ordered_at_min": r.ordered_at,
                "status": "resulted" if ready else "pending",
                "result": r.text if ready else f"Pending (expected at +{r.ready_at} min)",
            }
        )
    return {
        "clock": clock_label(state),
        "minutes_since_arrival": state.clock_min,
        "vitals": vitals_view(state).model_dump(),
        "results": results,
        "actions": list(state.done_actions),
    }


# =========================================================================== orders (one at a time)
def place_order(state: CaseState, case: CaseSpec, option_id: str) -> tuple[GradedItem, str]:
    stage = case.stages[state.stage_id]
    if state.status != "active":
        raise EngineError("Case already completed")
    if stage.kind != "orders":
        raise EngineError("This stage does not take individual orders")
    opt = next((o for o in available_options(stage, state) if o.id == option_id), None)
    if opt is None:
        raise EngineError(f"Unknown order: {option_id}")
    if option_id in state.stage_orders:
        raise EngineError("Already ordered")
    if stage.budget is not None and len(state.stage_orders) >= stage.budget:
        raise EngineError("Order budget for this stage is used up")
    out = resolve_outcome(opt, state)
    clock_before = state.clock_min
    _note_flag_causes(state, stage, opt.label, out.grade, out.effects.flags)
    _apply_effects(state, out.effects, clock_before)
    pts = POINTS[out.grade]
    state.score += pts
    state.stage_points += pts
    state.stage_orders.append(option_id)
    item = GradedItem(
        option_id=opt.id,
        label=opt.label,
        grade=out.grade,
        points=pts,
        feedback=out.feedback,
        ideal_better=out.ideal_better if out.grade == "acceptable" else None,
        anchor=opt.anchor,
    )
    state.stage_items.append(item)
    state.done_actions.append(f"[+{clock_before} min] Ordered: {opt.label}")
    text = out.result or "Done."
    ready_at = clock_before + (out.result_delay_min or 0)
    if out.result:
        state.results.append(
            ResultEntry(
                option_id=opt.id,
                label=opt.label,
                ordered_at=clock_before,
                ready_at=ready_at,
                text=out.result,
                stage_id=stage.id,
            )
        )
    shown = text if not out.result_delay_min else f"Sample sent. Result expected in about {out.result_delay_min} min."
    return item, shown


# =========================================================================== stage completion
def _kendall(order: list[str], ideal: list[str]) -> int:
    pos = {x: i for i, x in enumerate(ideal)}
    seq = [pos[x] for x in order]
    return sum(1 for i in range(len(seq)) for j in range(i + 1, len(seq)) if seq[i] > seq[j])


def grade_submission(state: CaseState, case: CaseSpec, answer: Answer) -> list[GradedItem]:
    """Grade multi / single / rank / info answers (orders are graded on placement)."""
    stage = case.stages[state.stage_id]
    sel = list(answer.selected)
    if stage.kind == "info":
        return []
    opts = {o.id: o for o in available_options(stage, state)}
    if len(set(sel)) != len(sel):
        raise EngineError("Duplicate selections")
    for s in sel:
        if s not in opts:
            raise EngineError(f"Unknown option: {s}")

    items: list[GradedItem] = []
    clock_before = state.clock_min
    if stage.kind == "rank":
        if sorted(sel) != sorted(stage.rank_ideal):
            raise EngineError("Ranking must include every item exactly once")
        d = _kendall(sel, stage.rank_ideal)
        grade = "ideal" if d == 0 else "acceptable" if d <= 1 else "not_useful" if d <= 3 else "harmful"
        lab = {o.id: o.label for o in stage.options}
        fb = {
            "ideal": "Your priority order matches the ideal sequence.",
            "acceptable": "Almost: one neighbouring pair is swapped compared with the ideal sequence.",
            "not_useful": "Several steps are out of priority order.",
            "harmful": "The order is far from ideal; the sequence of actions matters in this emergency.",
        }[grade]
        items.append(
            GradedItem(
                option_id="ranking",
                label="Your order: " + " > ".join(lab[x] for x in sel),
                grade=grade,
                points=POINTS[grade],
                feedback=fb + " Ideal order: " + " > ".join(lab[x] for x in stage.rank_ideal) + ".",
                ideal_better="Ideal order: " + " > ".join(lab[x] for x in stage.rank_ideal) if grade == "acceptable" else None,
                anchor=stage.options[0].anchor,
            )
        )
        return items

    n = len(sel)
    if stage.kind == "single" and n != 1:
        raise EngineError("Choose exactly one option")
    if stage.kind == "multi":
        if n < stage.min_select:
            raise EngineError(f"Select at least {stage.min_select}")
        if stage.max_select is not None and n > stage.max_select:
            raise EngineError(f"Select at most {stage.max_select}")

    groups_taken: set[str] = set()
    for oid in sel:
        opt = opts[oid]
        out = resolve_outcome(opt, state)
        grade, fb, better, eff = out.grade, out.feedback, out.ideal_better, out.effects
        if opt.group and opt.group in groups_taken:
            grade, better = "not_useful", None
            fb = f"A second drug from the same class ({opt.group}) adds nothing; one is enough."
            eff = type(eff)()
        elif opt.group and grade == "ideal":
            # only a correct pick fills the class; a wrong dose first must not turn the right one into a duplicate
            groups_taken.add(opt.group)
        _note_flag_causes(state, stage, opt.label, grade, eff.flags)
        _apply_effects(state, eff, clock_before)
        if out.result:
            state.results.append(
                ResultEntry(
                    option_id=opt.id, label=opt.label, ordered_at=clock_before, ready_at=clock_before,
                    text=out.result, stage_id=stage.id,
                )
            )
        state.done_actions.append(f"[+{clock_before} min] {opt.label}")
        items.append(
            GradedItem(
                option_id=opt.id, label=opt.label, grade=grade, points=POINTS[grade], feedback=fb,
                ideal_better=better if grade == "acceptable" else None, anchor=opt.anchor,
            )
        )
    return items


def _missed_items(state: CaseState, stage: Stage, chosen_ids: set[str]) -> list[GradedItem]:
    out: list[GradedItem] = []
    if stage.kind not in ("orders", "multi"):
        return out
    by_id = {o.id: o for o in stage.options}
    for slot in state.stage_slots:
        if chosen_ids & set(slot):
            continue
        opt = by_id[slot[0]]
        oc = resolve_outcome(opt, state)
        label = " or ".join(by_id[i].label for i in slot)
        out.append(
            GradedItem(
                option_id=slot[0], label=label, grade="ideal", points=MISSED_IDEAL, kind="missed",
                feedback=f"Missed ideal item: {label}. {oc.feedback}", anchor=opt.anchor,
            )
        )
    return out


def _derive_flags(state: CaseState) -> None:
    acc = (state.score / state.max_so_far) if state.max_so_far > 0 else 0.0
    state.flags["accuracy_high"] = acc >= 0.8
    f = state.flags
    # adaptive difficulty: complication on day 3 for late reperfusion, medium/hard levels,
    # or when an easy-level student is performing strongly (extra challenge).
    f["day3_trigger"] = bool(f.get("late_reperf") or f["level"] in ("medium", "hard") or f["accuracy_high"])


def finish_stage(
    state: CaseState, case: CaseSpec, answer: Answer | None = None
) -> tuple[Move, str | None]:
    """Complete the current stage: grade (non-order kinds), add missed-ideal penalties, route.
    Returns the Move and the next stage id (None when the case is complete)."""
    if state.status != "active":
        raise EngineError("Case already completed")
    stage = case.stages[state.stage_id]
    answer = answer or Answer()
    chosen_before = list(state.stage_orders)
    if stage.kind == "orders":
        if not chosen_before:
            raise EngineError("Order at least one test before finishing this stage")
        items = list(state.stage_items)
        chosen_ids = set(chosen_before)
    else:
        graded = grade_submission(state, case, answer)
        if state.stage_retry:
            _mark_delayed(graded)
        items = graded
        chosen_ids = {i.option_id for i in graded}
        state.score += sum(i.points for i in graded)
        state.stage_points += sum(i.points for i in graded)
    caused_by = _rescue_cause(state, stage)
    if stage.role == "rescue":
        removed = _zero_rescue_points(items, caused_by)
        state.score -= removed
        state.stage_points -= removed
    missed = _missed_items(state, stage, chosen_ids)
    for m in missed:
        state.score += m.points
        state.stage_points += m.points
    all_items = items + missed
    # positive points in one decision point never exceed its maximum (extra Acceptable picks cannot push past 100%)
    capped = 0
    if stage.role != "rescue":
        positive = sum(i.points for i in items if i.points > 0)
        capped = max(0, positive - state.stage_cap)
        state.score -= capped
        state.stage_points -= capped

    consequence = None
    clock_start = state.stage_clock_start
    if stage.time_min:
        state.clock_min += stage.time_min
    # consequence text from the worst chosen outcome that carries a result
    if stage.kind != "orders":
        for it in items:
            opt = next((o for o in stage.options if o.id == it.option_id), None)
            if opt:
                r = resolve_outcome(opt, state).result
                if r and it.grade in ("harmful", "not_useful"):
                    consequence = (consequence + " " if consequence else "") + r
    move = Move(
        stage_id=stage.id,
        stage_title=stage.title,
        clock_start=clock_start,
        clock_end=state.clock_min,
        items=all_items,
        points=state.stage_points,
        max_points=state.stage_max,
        ideal_labels=list(state.stage_ideal_labels),
        justification_text=answer.justification,
        consequence=consequence,
        role=stage.role,
        capped_points=capped,
        caused_by=caused_by,
    )
    state.history.append(move)

    _derive_flags(state)
    nxt: str | None = None
    for r in stage.routes:
        if cond_match(r.when, state):
            nxt = None if r.goto == "END" else r.goto
            break
    if nxt is None:
        state.status = "complete"
        state.outcome_summary = outcome_summary(state)
    else:
        _forfeit_care(state, case, case.stages[nxt])
        state.stage_id = nxt
        enter_stage(state, case)
        if case.stages[nxt].id == "day3":
            state.flags["day"] = 3
    return move, nxt


def _mark_delayed(items: list[GradedItem]) -> None:
    """Back at a decision point after a wrong choice: the right answer now counts as Delayed (+1)."""
    for it in items:
        if it.grade == "ideal":
            it.delayed = True
            it.grade = "acceptable"
            it.points = POINTS["acceptable"]
            it.ideal_better = "Ideal was to choose this the first time; the earlier wrong choice cost the patient time."
            it.feedback = "Delayed: the right choice, but only after a wrong one at this step. " + it.feedback


def _trigger_cause(state: CaseState) -> str | None:
    """The harmful choice that set the active complication trigger (e.g. ich_trigger, tamponade_trigger)."""
    for flag, cause in state.flag_causes.items():
        if flag.endswith("_trigger") and state.flags.get(flag):
            return cause
    return None


def _rescue_cause(state: CaseState, stage: Stage) -> str | None:
    return _trigger_cause(state) if stage.role == "rescue" else None


def _zero_rescue_points(items: list[GradedItem], caused_by: str | None) -> int:
    """A complication the student caused earns no points; its correct actions still show as Ideal."""
    removed = 0
    why = f" ({caused_by})" if caused_by else ""
    for it in items:
        if it.points > 0:
            removed += it.points
            it.points = 0
            it.feedback += f" Well managed, but this complication was caused by an earlier choice{why}, so it earns no points."
    return removed


def _forfeit_care(state: CaseState, case: CaseSpec, nxt: Stage) -> None:
    """Entering a rescue stage: core stages the patient will never reach keep their maximum, scored 0,
    and the loss is charged to the harmful choice that caused the detour."""
    if nxt.role != "rescue":
        return
    cause = _trigger_cause(state)
    for sid in nxt.forfeits:
        if _played(state, sid):
            continue
        st = case.stages[sid]
        _, labels, full_max = _stage_ideal(st, state)
        if full_max <= 0:
            continue
        why = f"because of {cause}" if cause else "because of an earlier harmful choice"
        state.history.append(
            Move(
                stage_id=st.id, stage_title=st.title, clock_start=state.clock_min, clock_end=state.clock_min,
                items=[GradedItem(
                    option_id=st.id, label=st.title, grade="harmful", points=0, kind="forfeited",
                    feedback=f"The patient never reached this care {why}; its {full_max} marks are lost.",
                    anchor=st.options[0].anchor if st.options else "",
                )],
                points=0, max_points=full_max, ideal_labels=labels, role="forfeited", caused_by=cause,
            )
        )
        state.max_so_far += full_max


# =========================================================================== outcome
def outcome_summary(state: CaseState) -> str:
    f = state.flags
    bits: list[str] = []
    if f.get("variant") == "hard":
        if f.get("tamponade_trigger"):
            bits.append(
                "Type A aortic dissection was missed: reperfusion/antithrombotic therapy led to rupture into the "
                "pericardium and tamponade, which you then had to manage."
            )
        else:
            bits.append(
                "Type A aortic dissection recognised before reperfusion; CT, beta-blocker control and urgent surgery."
            )
    else:
        if f.get("ich_trigger"):
            bits.append(
                "Fibrinolysis was given despite a stroke 4 months ago (absolute contraindication): intracranial haemorrhage."
            )
        elif f.get("reperfused"):
            how = "primary PCI" if f["reperfused"] == "pci" else "fibrinolysis"
            bits.append(f"Inferior STEMI reperfused by {how}" + (" (late: larger infarct)." if f.get("late_reperf") else "."))
            after = {
                "angio": "Transferred after fibrinolysis for angiography and PCI of the culprit artery within 24 hours.",
                "rescue": "Fibrinolysis failed; rescue PCI opened the artery.",
                "none": "No angiography after fibrinolysis: re-infarction followed.",
                "relysis": "Fibrinolysis was repeated instead of PCI.",
            }.get(f.get("after_lysis") or "")
            if after:
                bits.append(after)
        if f.get("shocks"):
            bits.append(f"VF after reperfusion required {f['shocks']} shock(s).")
        if _played(state, "day3"):  # only events that actually happened
            bits.append("Day-3 papillary muscle rupture with acute MR was managed.")
    return " ".join(bits) or "Case completed."


def final_review(state: CaseState) -> dict[str, Any]:
    """Move-by-move review beside the ideal path (used by Exam mode at the end, and Teaching on demand)."""
    moves = []
    for m in state.history:
        moves.append(
            {
                "stage": m.stage_title,
                "your_choices": [
                    {"label": i.label, "grade": GRADE_LABEL[i.grade], "points": i.points, "feedback": i.feedback,
                     "ideal_better": i.ideal_better, "citations": i.citations, "missed": i.kind == "missed",
                     "forfeited": i.kind == "forfeited", "delayed": i.delayed}
                    for i in m.items
                ],
                "ideal_path": m.ideal_labels,
                "points": m.points,
                "max_points": m.max_points,
                "consequence": m.consequence,
                "role": m.role,
                "capped_points": m.capped_points,
                "caused_by": m.caused_by,
                "justification": {
                    "text": m.justification_text, "score": m.justification_score, "comment": m.justification_comment
                } if m.justification_text else None,
            }
        )
    pct = round(100 * state.score / state.max_so_far) if state.max_so_far else 0
    return {
        "final_score": state.score,
        "maximum": state.max_so_far,
        "percent": pct,
        "justification_score": state.just_score,
        "justification_max": state.just_max,
        "outcome": state.outcome_summary,
        "moves": moves,
    }
