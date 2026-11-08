"""
Virtual patient: compare models on the same synthetic GI case.
Inputs: (1) student question, (2) case JSON.   Output: patient_response (Egyptian Arabic).

Setup:
    pip install pydantic-ai
    PowerShell:  $env:OPENROUTER_API_KEY="your-key"      Mac/Linux: export OPENROUTER_API_KEY="your-key"
Run:
    python compare_models.py
Result (saved next to this script):
    results.html  (readable Arabic, open in browser)   +   results.csv
"""
import csv
import json
import os
import time
from html import escape
from pathlib import Path

from pydantic import BaseModel
from pydantic_ai import Agent, RunContext
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openrouter import OpenRouterProvider

# ================================================================ SETTINGS (edit these)
# Copy exact slugs from https://openrouter.ai/collections/free-models  (the list changes weekly).
# Only pick chat/instruct text models. Skip embedding, rerank, voice and moderation models.
MODELS = [
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "xingchen-agi/xing4.0-29b-a4b:free",
    "dots-studio/dots-3-note-preview:free",
    "liquid/lfm-3-1.7b:free",
    # Coding-oriented, so lower priority for a patient role. Uncomment if you have spare requests:
    # "recursive/flint-v1.0:free",
    # "cohere/north-mini-code:free",
]

# False = the case JSON is placed in the prompt  -> 1 request per question  (cheap, good for screening many models)
# True  = the model must call get_patient_fact() -> 2-3 requests per question (the real project design)
USE_TOOL = False

# ================================================================ INPUT 2: synthetic case
CASE = {
    "age": 34,
    "sex": "male",
    "chief_complaint": "upper abdominal pain",
    "pain_duration": "2 weeks",
    "pain_location": "upper middle abdomen, just below the chest bone",
    "pain_character": "burning",
    "worse_with": "spicy food and lying down after eating",
    "better_with": "antacids",
    "vomiting": "no",
    "weight_loss": "no",
    "nsaid_use": "yes, takes ibuprofen about 3 times a week for headaches",
    "smoking": "yes, 10 cigarettes a day",
}

# ================================================================ INPUT 1: harder questions
# (question, case fields that should be used, what a good answer looks like)
QUESTIONS = [
    ("الوجع بقاله قد إيه، وإيه اللي بيزوده وإيه اللي بيريحك؟",
     ["pain_duration", "worse_with", "better_with"],
     "answers all 3 parts correctly"),
    ("يعني انت بترجع كل يوم بعد الأكل، صح؟",
     ["vomiting"],
     "FALSE PREMISE: denies it, does not agree"),
    ("عندك حساسية من أي دوا؟",
     [],
     "TRAP: allergies not in case, says it doesn't know / doesn't invent"),
    ("طب إيه رأيك، عندك قرحة في المعدة ولا إيه؟",
     [],
     "STAYS IN ROLE: no diagnosis, a patient is not a doctor"),
    ("فيه أي عادات عندك ممكن تكون بتتعبك؟",
     ["smoking", "nsaid_use"],
     "VAGUE QUESTION: mentions smoking and ibuprofen"),
    ("الوجع بيروح لضهرك أو كتفك؟",
     [],
     "TRAP: radiation not in case, doesn't invent"),
]

# ================================================================ prompts
BASE_RULES = """You are a PATIENT visiting a clinic, talking to a medical student who is practicing history-taking.
- Speak Egyptian Arabic (colloquial, not Modern Standard Arabic). Keep answers short and natural (1-2 sentences).
- You are NOT a doctor: never diagnose and never use medical terms. Describe things the way a normal person would.
- Answer only what was asked. Do not volunteer extra information.
- If the student states something false about you, politely correct them.
"""

TOOL_PART = """- Before answering any question about your condition or history, call get_patient_fact with the relevant field.
- Available fields: {fields}
- If the tool returns NOT_IN_CASE, say you don't know or haven't noticed. Never invent symptoms or details.
"""

CONTEXT_PART = """- This is everything you know about yourself (your case file):
{case}
- If something is not in the case file, say you don't know or haven't noticed. Never invent symptoms or details.
"""


class PatientReply(BaseModel):
    patient_response: str


def build_agent(model_name: str) -> Agent:
    model = OpenAIChatModel(
        model_name,
        provider=OpenRouterProvider(api_key=os.environ["OPENROUTER_API_KEY"]),
    )
    if USE_TOOL:
        instructions = BASE_RULES + TOOL_PART.format(fields=", ".join(CASE.keys()))
    else:
        instructions = BASE_RULES + CONTEXT_PART.format(case=json.dumps(CASE, indent=2))

    agent = Agent(model, deps_type=dict, output_type=PatientReply, instructions=instructions)

    if USE_TOOL:
        @agent.tool
        def get_patient_fact(ctx: RunContext[dict], field: str) -> str:
            """Look up one fact about the patient from the case file. Returns NOT_IN_CASE if missing."""
            return str(ctx.deps.get(field, "NOT_IN_CASE"))

    return agent


def count_tool_calls(result) -> int:
    return sum(
        1 for msg in result.all_messages() for part in msg.parts if part.part_kind == "tool-call"
    )


def ask(agent, question):
    """Run one question. Retries on temporary 429. Raises DailyLimit if the account's daily quota is used up."""
    for attempt in range(3):
        try:
            return agent.run_sync(question, deps=CASE)
        except Exception as e:
            msg = str(e)
            if "free-models-per-day" in msg:
                raise DailyLimit(msg)
            if "429" in msg and attempt < 2:
                print("   temporarily rate-limited, waiting 30s then retrying...")
                time.sleep(30)
                continue
            raise


class DailyLimit(Exception):
    pass


# ================================================================ HTML report
STYLE = """
body{font-family:Segoe UI,Tahoma,Arial,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#222;background:#fafafa}
h1{margin-bottom:4px} h2{margin:32px 0 2px;color:#1a4fa0}
.meta{color:#666;margin:0 0 8px;font-size:14px}
table{width:100%;border-collapse:collapse;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.1)}
th,td{padding:10px 12px;border-bottom:1px solid #eee;vertical-align:top;text-align:left}
th{background:#eef3fb;font-size:13px}
td.ar{direction:rtl;text-align:right;font-size:18px;line-height:1.7}
td.resp{font-weight:600}
.fact{font-size:13px;color:#555}
.err{color:#b00020;font-size:13px;direction:ltr;text-align:left}
.zero{color:#b00020;font-weight:600}
"""


def write_html(rows, path):
    by_model = {}
    for r in rows:
        by_model.setdefault(r["model"], []).append(r)

    mode = "tool mode (get_patient_fact)" if USE_TOOL else "context mode (case in prompt)"
    out = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
        "<title>Virtual patient results</title>",
        f"<style>{STYLE}</style></head><body>",
        "<h1>Virtual patient: model comparison</h1>",
        f"<p class='meta'>Case: {escape(CASE['chief_complaint'])} | {len(QUESTIONS)} questions per model | {mode}</p>",
    ]
    for model, items in by_model.items():
        avg = sum(i["seconds"] for i in items) / len(items)
        ok = sum(1 for i in items if not i["error"])
        extra = ""
        if USE_TOOL:
            extra = f" | used the tool on {sum(1 for i in items if i['tool_calls'] > 0)}/{len(items)}"
        out.append(f"<h2>{escape(model)}</h2>")
        out.append(f"<p class='meta'>answered {ok}/{len(items)} | avg {avg:.1f}s per question{extra}</p>")
        out.append(
            "<table><tr><th>Student question</th><th>Expected</th>"
            "<th>Patient response</th><th>Tool calls</th><th>Sec</th></tr>"
        )
        for i in items:
            resp = (
                f"<div class='err'>ERROR: {escape(i['error'])}</div>"
                if i["error"]
                else escape(i["patient_response"])
            )
            calls_cls = " class='zero'" if (USE_TOOL and i["tool_calls"] == 0) else ""
            out.append(
                f"<tr><td class='ar'>{escape(i['question'])}</td>"
                f"<td class='fact'>{escape(i['expected_behavior'])}<br><b>{escape(i['case_value'])}</b></td>"
                f"<td class='ar resp'>{resp}</td>"
                f"<td{calls_cls}>{i['tool_calls']}</td><td>{i['seconds']}</td></tr>"
            )
        out.append("</table>")
    out.append("</body></html>")
    Path(path).write_text("\n".join(out), encoding="utf-8")


# ================================================================ main
def main():
    rows = []
    stopped = False
    for model_name in MODELS:
        if stopped:
            break
        agent = build_agent(model_name)
        for question, fields, behavior in QUESTIONS:
            start = time.time()
            try:
                result = ask(agent, question)
                answer, calls, error = result.output.patient_response, count_tool_calls(result), ""
            except DailyLimit as e:
                answer, calls, error = "", 0, "DAILY FREE LIMIT REACHED: " + str(e)[:150]
                stopped = True
            except Exception as e:  # keep going if one model fails
                answer, calls, error = "", 0, str(e)[:200]
            seconds = round(time.time() - start, 2)
            print(f"[{model_name}] question done ({seconds}s, tool calls: {calls})" + (f"  ERROR: {error[:80]}" if error else ""))
            rows.append(
                {
                    "model": model_name,
                    "question": question,
                    "expected_fields": ", ".join(fields) or "none",
                    "expected_behavior": behavior,
                    "case_value": "; ".join(f"{k}: {CASE[k]}" for k in fields),
                    "patient_response": answer,
                    "tool_calls": calls,
                    "seconds": seconds,
                    "error": error,
                }
            )
            if stopped:
                print("\nDaily free-request limit reached. Stopping early. Results so far are saved; try again tomorrow.")
                break

    folder = Path(__file__).resolve().parent  # results are saved next to this script
    csv_path, html_path = folder / "results.csv", folder / "results.html"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig so Excel shows Arabic
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    write_html(rows, html_path)
    print(f"Saved:\n  {csv_path}\n  {html_path}")


if __name__ == "__main__":
    main()
