# AI Clinical Exam Trainer: AI & Clinical Intelligence part

One AI agent that gives a student a **personalised, branching clinical journey** (Case 1: *Chest pain at 3 a.m.*),
built from the 12 faculty lectures. Matches the two diagrams: placement test -> personalised case -> MCQ loop ->
clinical state -> completion, and the "Clinical Case Agent" loop (retrieve -> next path -> update state -> next scenario + MCQ).

## Stack (as in the task table)
PydanticAI (agent) · pydantic-graph (progression loop) · Pydantic (state, structured outputs) · MiniLM embeddings + in-memory search (RAG) ·
OpenRouter (free DeepSeek model by default, with an automatic free fallback) · FastAPI (API).

## Quick start
```bash
cd clinical_trainer
python3 -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                        # runtime packages + pytest + PyMuPDF
cp .env.example .env                                       # then put your OPENROUTER_API_KEY in .env
python -m scripts.ingest                                   # only after changing data/lectures: re-extracts them into data/kb (commit it)
python -m pytest -q                                        # 35 tests, fully offline (mock LLM)
python -m app.cli --placement --mode teaching              # play in the terminal: placement test, then the case
python -m app.cli --level hard --mode exam                 # skip placement, pick a level
uvicorn app.api:app --reload                               # API + docs at http://127.0.0.1:8000/docs
```
Switching `EMBEDDER` (default / hash) is safe: each embedder has its own vectors.

The lecture index is committed in `data/kb/` (`chunks.json` = 354 text chunks, `vectors_default.npz` = their MiniLM
vectors), so running the app needs neither PyMuPDF nor a vector database. The MiniLM model itself (~80 MB) is downloaded
on first use and cached (`~/.cache/chroma/onnx_models`, or `/tmp` where that is not writable).

## How it maps to your diagrams
| Diagram box | Code |
|---|---|
| 12 lectures -> RAG | `app/rag.py` (PyMuPDF -> chunks -> MiniLM vectors -> in-memory cosine search, metadata = lecture + page) |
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

---

# Backend (accounts, database, API for the frontend)

The backend adds users, a database and ownership on top of the AI part, **without changing the clinical logic**.
It lives in `app/backend/` and calls the same `TrainerService` methods as `app/api.py`.
Hana's frontend guide is in **[docs/API_FOR_FRONTEND.md](docs/API_FOR_FRONTEND.md)**.

## Quick start (Windows)
Double-click **`Run Backend.bat`**. The first run creates `.venv` and installs packages. Then it starts the API in
**fake mode** (offline fake AI, free, no API key) at http://localhost:8000 and opens http://localhost:8000/docs.

## Manual setup
```bash
python -m venv .venv && .venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt                       # requirements.txt alone is enough to run the API
python -m scripts.fix_blocked_pyd                         # Windows only: see "Windows note" below
copy .env.example .env                                    # macOS/Linux: cp .env.example .env
alembic upgrade head                                      # create / update the database (also done at startup)
uvicorn app.backend.main:app --reload                     # http://127.0.0.1:8000/docs
python -m pytest -q                                       # 49 tests, fully offline
```
`app.backend.main:app` is the API to run. `app.api:app` (Farah's original, with no login) still works for quick AI tests.

## .env keys
| Key | Default | Meaning |
|---|---|---|
| `FAKE_LLM` | `0` (`1` in `.env.example`) | `1` = offline fake model from `tests/fakes.py` + hash embedder. Free. Use it for frontend work |
| `OPENROUTER_API_KEY` | | needed only when `FAKE_LLM=0` |
| `MODEL_ID` | `deepseek/deepseek-v4-flash-0731:free` | main model (free). The paid demo model `deepseek/deepseek-v4.1-flash` is a commented line in `.env.example` |
| `FALLBACK_MODEL_ID` | `openrouter/free` | used automatically if `MODEL_ID` fails |
| `DATABASE_URL` | `sqlite:///data/app.db` (on Vercel: a temporary `/tmp` file) | relative SQLite paths are taken from the project folder. PostgreSQL: `postgresql+psycopg://user:pass@host:5432/db` (and `pip install "psycopg[binary]"`) |
| `DB_AUTO_MIGRATE` | `1` | run `alembic upgrade head` when the API starts |
| `APP_ENV` | `development` | `production` makes the cookie `Secure` and requires `JWT_SECRET` |
| `JWT_SECRET` | random per run in development | long random string. Without it, everyone is logged out when the server restarts |
| `JWT_DAYS` | `7` | how long a login lasts |
| `KB_DIR` | `data/kb` | folder with the lecture index (`chunks.json` + vectors) |
| `MODEL_CACHE_DIR` | `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2` | where the MiniLM model is downloaded |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | frontend dev servers allowed to send the cookie |
| `LOGIN_MAX_FAILURES` / `LOGIN_WINDOW_SECONDS` | `5` / `900` | login rate limit per IP + email |

## Deploying on Vercel
`vercel.json` (repo root) deploys this folder as the `clinical_trainer` service, served under `/api`, next to the frontend.
Vercel installs `requirements.txt` only, which must stay under the 500 MB function limit: keep test and build tools in
`requirements-dev.txt`. The deployment is read-only except `/tmp`. Environment variables to set in the Vercel project:

| Key | Value |
|---|---|
| `APP_ENV` | `production` |
| `JWT_SECRET` | a long random string (required in production; logins break across instances without it) |
| `OPENROUTER_API_KEY` | your key (or `FAKE_LLM=1` for a free demo) |
| `DATABASE_URL` | a PostgreSQL URL, and uncomment `psycopg[binary]` in `requirements.txt`. Without it, a temporary SQLite file in `/tmp` is used: accounts and progress are lost whenever the function restarts |

## Database
SQLAlchemy 2 models are in `app/backend/db.py`. Alembic migrations are in `alembic/versions/`. They work on SQLite and PostgreSQL (JSON columns become JSONB on PostgreSQL).

| Table | Content |
|---|---|
| `users` | id, email (unique), argon2 password hash, name, doctor_gender (male/female), created_at |
| `placement_sessions` | id, user_id, state (Farah's `PlacementState` as JSON), level, score, weak_topics, created_at, finished_at |
| `case_sessions` | id, user_id, placement_id, mode, level, state (`CaseState` as JSON), status (in_progress/finished), score, max_score, started_at, updated_at, finished_at |
| `events` | every API action: time, user, session, type (`case_order`, `case_submit`, `login_failed`…), status code, payload (request + short result) |
| `llm_calls` | every model request: time, model, call type (placement/narrate/justification), latency, success/error, tokens, cost (when the provider returns it), user, session |

`app/backend/store.py` is the database version of Farah's `Store` interface. Sessions survive a server restart.
Tests of the AI part still use her in-memory store.

After changing a model in `db.py`: `alembic revision --autogenerate -m "what changed"`, check the file, then `alembic upgrade head`.

## Accounts and ownership
- `POST /auth/register | /auth/login | /auth/logout`, `GET /auth/me`. Passwords are hashed with argon2. The login is a JWT in an
  httpOnly cookie (`SameSite=Lax`, `Secure` in production). Wrong logins are rate-limited (HTTP 429).
- Every placement and case endpoint needs a login. Another user's session returns **404**.
- Home page: `GET /me/sessions`, `GET /me/history`, `POST /case/{id}/resume`.
- Each new case gets its own id, so one placement test can start several cases.

## Frontend contract
- `frontend-contract/api-types.ts` is generated from the OpenAPI schema (openapi-typescript). `index.ts` adds friendly names and a `fetch` helper.
- After any API change, run **`frontend-contract\Regenerate Types.bat`** (or `python -m scripts.export_openapi`, then
  `npm run generate` in `frontend-contract/`). A test fails if `openapi.json` is out of date.
- `python -m scripts.make_api_examples` records real responses from the fake model into `docs/api-examples.json`.

## Windows note
If Windows Application Control blocks SQLAlchemy's compiled `.pyd` files ("An Application Control policy has blocked
this file"), run `python -m scripts.fix_blocked_pyd`. It renames them to `.pyd.blocked`, and SQLAlchemy then uses its pure-Python
code. `Run Backend.bat` does this automatically. Run it again after reinstalling SQLAlchemy.
