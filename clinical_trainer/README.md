# AI Clinical Exam Trainer: AI & Clinical Intelligence part

One AI agent that gives a student a **personalised, branching clinical journey** (Case 1: *Chest pain at 3 a.m.*),
built from the 12 faculty lectures. Matches the two diagrams: placement test -> personalised case -> MCQ loop ->
clinical state -> completion, and the "Clinical Case Agent" loop (retrieve -> next path -> update state -> next scenario + MCQ).

## Stack (as in the task table)
PydanticAI (agent) · pydantic-graph (progression loop) · Pydantic (state, structured outputs) · ChromaDB (RAG) ·
OpenRouter (free DeepSeek model by default, with an automatic free fallback) · FastAPI (API).

## Quick start
```bash
cd clinical_trainer
python3 -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                       # then put your OPENROUTER_API_KEY in .env
python -m scripts.ingest                                   # index the 12 lectures into ChromaDB (first run downloads an ~80 MB embedding model)
python -m pytest -q                                        # 35 tests, fully offline (mock LLM)
python -m app.cli --placement --mode teaching              # play in the terminal: placement test, then the case
python -m app.cli --level hard --mode exam                 # skip placement, pick a level
uvicorn app.api:app --reload                               # API + docs at http://127.0.0.1:8000/docs
```
Switching `EMBEDDER` (default / hash) is safe: each embedder uses its own collection.

## How it maps to your diagrams
| Diagram box | Code |
|---|---|
| 12 lectures -> RAG | `app/rag.py` (PyMuPDF -> chunks -> ChromaDB, metadata = lecture + page) |
| AI Agent | `app/llm.py` (3 PydanticAI agents, one model) |
| Placement Test -> Student Level | `app/placement.py` |
| Personalised initial scenario / MCQ / scenarios A,B,C / Update Clinical State / Case completed? | `app/case_data.py` (blueprint) + `app/engine.py` (rules) |
| Clinical Case Agent (LangGraph box) | `app/graph.py` (pydantic-graph: retrieve -> determine path + update state -> generate / finalize) |
| Wait for student answer | the API call itself (`POST /case/{id}/submit`) |

## Key design decision: who decides grades?
**Grades and points are never decided by the LLM.** Every option in `case_data.py` has a fixed grade
(Ideal / Acceptable / Not useful / Harmful), feedback and a lecture anchor, so the tree is reviewable by Dr. Mohamed and
nothing clinical is invented at run time. The LLM does the parts where language matters:
1. **Placement questions**: generated fresh each time from random lecture passages (RAG), adaptive difficulty, 10 questions,
   always covering the 6 lectures Case 1 is built on. Level = difficulty-weighted score (>=70% hard, >=40% medium, else easy).
2. **Scenario narration** personalised to the level and weak topics, plus a Socratic hint (Teaching mode). Output is rejected and the
   authored text used if the model changes any number or mentions grades.
3. **Written justification** (after the reperfusion and dissection decisions): scored 0-2 against a rubric, lenient on meaning,
   never changes the branch.
If the model is slow, rate-limited or down, the case keeps running on the authored text (only placement needs the LLM).

## Case 1 rules implemented (from the raw case file, section 6)
Levels (placement chooses) · branching that merges at fixed points · 4 grades with the points table (+3 / +1 / -1 / -3, missed ideal -1) ·
points on every move, running score vs maximum so far, final score · no shotgun ordering (budget of 8 tests, time cost each, one at a time,
result before the next decision, **search box over 23 options, no visible list**, troponin result arrives 60 min later) ·
vitals that drift as the clock moves · consequences, not Game Over (harmful move -> complication to manage: tamponade, ICH, VF shocks) ·
multi-select, ranking and search answers · Teaching mode (grade + points + feedback after every move) vs Exam mode (everything held, then
move-by-move review beside the ideal path) · read-only patient file without grades · no Back button · adaptive difficulty (day-3 papillary muscle
rupture appears after late reperfusion, at medium/hard levels, or when an easy-level student scores >=80% so far) · Dr. Mohamed's decisions
(clopidogrel with lysis, ticagrelor with lysis = Not useful, ICD before discharge = Not useful, dissection trap only on Hard, ESC 2026 HF wording).
No ESC guideline text is stored anywhere.

## API (all JSON)
| Call | Purpose |
|---|---|
| `POST /placement/start` `{}` | first question (answer key never sent) |
| `POST /placement/answer` `{session_id, choice 0-3}` | next question, or level + review with explanations |
| `POST /case/start` `{session_id, mode: teaching/exam}` | starts at the level from placement (`level` can be passed for testing) |
| `GET /case/{id}/search?q=` | search the hidden test list (empty until you type) |
| `POST /case/{id}/order` `{option_id}` | order one test; returns result, time, vitals (+ grade in Teaching) |
| `POST /case/{id}/submit` `{selected:[...], justification}` | submit the stage (for order stages: finish) -> next stage or final review |
| `GET /case/{id}` · `/patient-file` · `/review` | current stage · read-only file · final review |

Sessions are in memory behind the `Store` interface (`app/service.py`); state is plain Pydantic, so a PostgreSQL store only needs
`model_dump_json()` / `model_validate_json()`.

## Items for clinical review (Dr. Mohamed)
Everything is anchored to a lecture in `anchor`; these options are **not directly covered by the 12 lectures** (`needs_review=True`)
and need confirming before release:
- `loading/nsaid`, `ward/w_nsaid`: NSAID harm taken from the Heart failure lecture's "not recommended" list
- `dissection_mgmt/opioid`: opioid analgesia (Acceptable)
- `tamponade/tp_pericardiocentesis`, `tp_diuretic`: pericardiocentesis as a bridge in a ruptured dissection; diuretic in tamponade
- the whole `ich` stage (intracranial haemorrhage management is not in any lecture)
- `day3/d3_bb`, `d3_cath`
Also his call: MRA at discharge is graded Ideal (LVEF 40%, lecture: MRA when EF <= 40%); "late reperfusion" = more than 60 min from arrival to the start of reperfusion.

## Not tested here (be aware)
My sandbox cannot reach OpenRouter or HuggingFace, so **nothing was run against a real LLM**; the 35 tests use a mock model and the offline hash embedder.
Please check first: (1) the model ids in `.env` still exist on OpenRouter (`openrouter/free` is the fallback), (2) whether the free model
follows the JSON format (`OUTPUT_MODE=prompted`; try `tool` if not), (3) placement question quality, (4) retrieval quality with the default embedder.
