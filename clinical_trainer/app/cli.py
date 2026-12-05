"""Play the case in the terminal (no frontend needed).

  python -m app.cli --level easy --mode teaching        # skip placement, pick a level
  python -m app.cli --placement --mode exam             # take the placement test first (needs API key)
"""
from __future__ import annotations

import argparse
import asyncio

from .engine import EngineError
from .llm import LLM
from .models import Answer
from .rag import KnowledgeBase
from .service import TrainerService


def hr(c="-"):
    print(c * 72)


def show_status(r):
    v = r["vitals"]
    sc = "" if r["score"] is None else f"   SCORE {r['score']}/{r['max_so_far']}"
    print(f"[{r['clock']} | +{r['minutes_since_arrival']} min]  HR {v['hr']}  BP {v['bp']}  RR {v['rr']}  "
          f"SpO2 {v['spo2']}%  T {v['temp']}  {v['rhythm']}{sc}")


def show_stage(r):
    s = r["stage"]
    hr("=")
    show_status(r)
    print(f"\n## {s['title']}  ({s['phase']})\n")
    print(s["narrative"])
    if s.get("hint"):
        print(f"\n  Hint: {s['hint']}")
    print(f"\n{s['prompt']}")


def show_move(m):
    if not m:
        return
    hr()
    if "items" not in m:
        print(m["note"])
        if m.get("consequence"):
            print("  ->", m["consequence"])
        return
    for i in m["items"]:
        tag = "MISSED IDEAL" if i.get("missed") else i["grade"]
        print(f"  [{tag:>12} {i['points']:+d}] {i['label']}")
        print(f"      {i['feedback']}")
        if i.get("ideal_better"):
            print(f"      Ideal is better: {i['ideal_better']}")
        if i.get("citations"):
            print(f"      Lecture: {', '.join(i['citations'])}")
    print(f"  Stage points: {m['points']} / {m['max_points']}")
    if m.get("consequence"):
        print("  CONSEQUENCE:", m["consequence"])
    if m.get("justification_feedback"):
        print("  Justification feedback:", m["justification_feedback"])


def show_review(rv):
    hr("=")
    print(f"FINAL SCORE: {rv['final_score']} / {rv['maximum']}  ({rv['percent']}%)")
    print(f"Justification: {rv['justification_score']} / {rv['justification_max']}")
    print("Outcome:", rv["outcome"])
    for m in rv["moves"]:
        hr()
        print(f"{m['stage']}   {m['points']}/{m['max_points']}")
        for c in m["your_choices"]:
            tag = "MISSED" if c["missed"] else c["grade"]
            print(f"  - [{tag} {c['points']:+d}] {c['label']}")
        print("  Ideal path:", "; ".join(m["ideal_path"]) or "-")


async def ask_placement(svc: TrainerService):
    r = await svc.placement_start()
    sid = r["session_id"]
    q = r["question"]
    while True:
        hr()
        print(f"Question {q['index'] + 1}/{q['total']}\n{q['stem']}")
        for i, o in enumerate(q["options"]):
            print(f"  {'ABCD'[i]}. {o}")
        ch = input("Answer (A-D): ").strip().upper()
        if ch not in list("ABCD"):
            continue
        res = await svc.placement_answer(sid, "ABCD".index(ch))
        if res["finished"]:
            print(f"\nLevel: {res['level'].upper()}  ({res['score_percent']}%). Weak topics: {', '.join(res['weak_topics']) or 'none'}")
            for it in res["review"]:
                mark = "OK " if it["correct"] else "X  "
                print(f" {mark}{it['question'][:70]}...\n     Right answer: {'ABCD'[it['correct_index']]}. {it['options'][it['correct_index']]}\n     {it['explanation']} ({it['lecture']})")
            return sid
        q = res["question"]


async def play(svc: TrainerService, sid, level, mode):
    r = await svc.case_start(sid, mode, level)
    sid = r["session_id"]
    while True:
        show_stage(r)
        s = r["stage"]
        ans = Answer()
        if s["kind"] == "orders":
            while True:
                q = input(f"\nSearch a test ({s['budget_left']} left; 'done' to finish): ").strip()
                if q == "done":
                    break
                hits = svc.search_orders(sid, q)
                if not hits:
                    print("  no match")
                    continue
                for i, h in enumerate(hits):
                    print(f"  {i + 1}. {h['label']}")
                k = input("  order which number (blank = cancel): ").strip()
                if not k.isdigit() or not 1 <= int(k) <= len(hits):
                    continue
                try:
                    o = await svc.place_order(sid, hits[int(k) - 1]["id"])
                except EngineError as e:
                    print("  !", e)
                    continue
                s["budget_left"] = o["budget_left"]
                show_status(o)
                print("  RESULT:", o["result"])
                if "grading" in o:
                    g = o["grading"]
                    print(f"  [{g['grade']} {g['points']:+d}] {g['feedback']}")
                if not o["budget_left"]:
                    break
        else:
            for i, o in enumerate(s["options"]):
                print(f"  {i + 1}. {o['label']}")
            raw = input("Your answer (numbers, comma-separated; for ranking: first to last): ")
            try:
                ans.selected = [s["options"][int(x) - 1]["id"] for x in raw.replace(" ", "").split(",") if x]
            except (ValueError, IndexError):
                print("invalid")
                continue
        if s.get("justification_prompt"):
            ans.justification = input(f"{s['justification_prompt']}\n> ")
        try:
            r = await svc.submit(sid, ans)
        except EngineError as e:
            print("  !", e)
            continue
        show_move(r["move"])
        if r["complete"]:
            show_review(r["review"])
            return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", choices=["easy", "medium", "hard"])
    ap.add_argument("--mode", choices=["teaching", "exam"], default="teaching")
    ap.add_argument("--placement", action="store_true")
    a = ap.parse_args()
    kb = KnowledgeBase()
    kb.ensure_ready()
    svc = TrainerService(kb, LLM())
    print("LLM:", "configured" if svc.llm.available else "NOT configured (fallback narration; no placement/justification scoring)")

    async def run():
        sid = None
        if a.placement:
            sid = await ask_placement(svc)
        elif not a.level:
            raise SystemExit("Pass --level or --placement")
        await play(svc, sid, a.level, a.mode)

    asyncio.run(run())


if __name__ == "__main__":
    main()
