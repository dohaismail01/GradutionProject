# API guide for the frontend

This is the backend API for the AI Clinical Exam Trainer. You build the React + TypeScript screens on top of it.

- **Types:** `frontend-contract/api-types.ts` (generated) and `frontend-contract/index.ts` (friendly names + a `fetch` helper). Copy both files into your project.
- **Live docs:** start the backend and open http://localhost:8000/docs. You can try every call there.
- **All example responses** in this guide come from the fake model. The full, untrimmed list is in `docs/api-examples.json`.

---

## 1. Before you start

### Start the backend (free, no API key)
Double-click **`Run Backend.bat`** in the project folder. It starts the API at `http://localhost:8000` in **fake mode** (`FAKE_LLM=1`) and opens `/docs`.

In fake mode the AI is a fake model, so it costs nothing and works without internet:
- Placement questions all look like *"A patient is being assessed in the IHD clinic. Which statement is correct?"*. The right answer is the option called `"Correct statement"`. This makes it easy to test a high or low level.
- The scenario text is the real case text with one extra sentence at the end.
- Every written justification gets the comment `"Good reasoning."`.
- Grades, points, vitals, test results and branching are **real**. They come from the case file, not from the AI.

### Cookies: always send `credentials: "include"`
Login is an **httpOnly cookie** called `access_token`. You cannot read it from JavaScript, and you don't need to. The browser stores it and sends it with every request, **as long as every fetch uses `credentials: "include"`**. The `api()` helper in `index.ts` already does this.

```ts
import { api, type User, type CaseStage } from "./frontend-contract";

const me = await api<User>("/auth/me");
const c = await api<CaseStage>("/case/start", { body: { mode: "teaching", placement_id } });
```

CORS allows `http://localhost:5173` (Vite) and `http://localhost:3000`. Use one of these ports. If you need another port, ask me to add it to `CORS_ORIGINS`.

### Errors
Every error has a JSON body with `detail`:

| Status | Meaning | `detail` | What the screen should do |
|---|---|---|---|
| 400 | The action is not allowed right now | a sentence, e.g. `"Already ordered"`, `"Choose exactly one option"` | show `detail` as a message |
| 401 | Not logged in, or the login expired | `"Not logged in"` | go to the Login screen |
| 404 | The session does not exist, **or it belongs to another user** | `"Session not found"` | show "not found" and go Home |
| 409 | The email is already registered | `"This email is already registered"` | show it under the email field |
| 422 | The request body is wrong (missing field, bad value) | a list: `[{loc: ["body","email"], msg: "..."}]` | show `msg` next to the field named in `loc[1]` |
| 429 | Too many wrong logins | `"Too many failed logins. Try again in 840 seconds."` | show it. The `Retry-After` header gives the seconds |
| 503 | The AI could not write a placement question | a sentence | "AI is busy, try again" (never happens in fake mode) |

```json
// 422 example (register with bad values)
{ "detail": [
  { "loc": ["body", "email"], "msg": "Value error, not a valid email address" },
  { "loc": ["body", "password"], "msg": "String should have at least 8 characters" },
  { "loc": ["body", "doctor_gender"], "msg": "Input should be 'male' or 'female'" }
] }
```

### Teaching mode vs Exam mode (important)

| | Teaching | Exam |
|---|---|---|
| `score`, `max_so_far` | numbers, update after every move | **`null`** until the case is complete |
| Order result (`POST /order`) | `grading` = grade, points, feedback | `grading` = **`null`** (the result text is still shown) |
| After submit (`move`) | `TeachingMove`: `items` with grade, points, feedback, citations, plus `justification_feedback` | `ExamMove`: only `recorded` labels and `note: "Answer recorded. Grades are shown in the final review."` |
| `stage.hint` | a Socratic hint, or `null` | always **`null`** |
| `consequence` | shown | shown (the patient's response is part of the story) |
| Home page card score | shown | `null` while in progress |
| Final review | yes | yes, the same review |

To tell the two move types apart, use `isTeachingMove(move)` from `index.ts`. It checks for `"items" in move`.

**Rules for every case screen:** there is **no Back button**. A finished stage cannot be changed. The patient file never shows grades.

---

## 2. Screens and the calls they use

| Screen | Calls |
|---|---|
| Login / Register | `POST /auth/register`, `POST /auth/login`, `GET /auth/me` (on app load: am I logged in?) |
| Home | `GET /me/sessions`, `GET /me/history`, `POST /case/{id}/resume`, `POST /auth/logout` |
| Placement test | `POST /placement/start`, `POST /placement/answer` |
| Placement result | the last `POST /placement/answer` response (`finished: true`) |
| Mode choice | `POST /case/start` |
| Case screen (story, vitals, clock, score) | the response of `/case/start`, `/submit`, `/resume`, or `GET /case/{id}` |
| Test search box | `GET /case/{id}/search?q=` |
| Order test | `POST /case/{id}/order`, then `POST /case/{id}/submit` with `{}` when done |
| Pick one / Select all / Ranking / Justification | `POST /case/{id}/submit` |
| Patient file | `GET /case/{id}/patient-file` |
| Final review | `review` in the last `/submit` response, or `GET /case/{id}/review` |

---

## 3. Accounts

### `POST /auth/register`. Screen: Register
Sends:
```json
{ "email": "sara@example.com", "password": "password123", "name": "Sara Ali", "doctor_gender": "female" }
```
- `password`: at least 8 characters. `doctor_gender`: `"male"` or `"female"`.
- On success the user is **already logged in** (the cookie is set). Status **201**.

```json
{ "id": "1b0f…", "email": "sara@example.com", "name": "Sara Ali", "doctor_gender": "female",
  "created_at": "2026-12-05T13:21:30.112Z" }
```
Errors: 409 (email taken), 422 (bad field).

### `POST /auth/login`. Screen: Login
Sends `{ "email": "sara@example.com", "password": "password123" }`. Returns the same user object and sets the cookie.
Errors: 401 `"Wrong email or password"`, 429 after 5 wrong tries in 15 minutes.

### `POST /auth/logout`. Screen: Home (menu)
No body. Returns `{ "ok": true }` and removes the cookie.

### `GET /auth/me`. Screen: app start
Returns the user, or **401** if not logged in. Call it when the app loads to decide between Login and Home.

---

## 4. Home page

### `GET /me/sessions`. Screen: Home ("Continue" and "Finished" lists)
Everything the user started, **newest first**, in two lists.
```json
{
  "in_progress": [
    { "kind": "case", "id": "de08…", "status": "in_progress", "mode": "exam", "level": "medium",
      "score": null, "max_score": null, "progress": "Adjunctive therapy while reperfusion is arranged",
      "started_at": "2026-12-05T13:21:31.155Z", "finished_at": null }
  ],
  "finished": [
    { "kind": "case", "id": "d8e1…", "status": "finished", "mode": "teaching", "level": "easy",
      "score": 69, "max_score": 69, "progress": "Finished", "started_at": "…", "finished_at": "…" },
    { "kind": "placement", "id": "57fb…", "status": "finished", "mode": null, "level": "easy",
      "score": 33, "max_score": null, "progress": "Finished", "started_at": "…", "finished_at": "…" }
  ]
}
```
- `progress` is ready-made text for the card: the current stage title for a case, or `"Question 4 of 10"` for a placement test.
- For a placement, `score` is a percent.
- Unfinished case: the button calls `POST /case/{id}/resume`.
- Finished case: the button opens the final review (`GET /case/{id}/review`).
- Unfinished placement test: it cannot be resumed yet (see "Notes" at the end). Offer "Start a new placement test".

### `GET /me/history`. Screen: Home (progress / history section)
Finished results only, newest first.
```json
{
  "placements": [
    { "id": "57fb…", "level": "easy", "score_percent": 33,
      "weak_topics": ["CHD", "Arrhythmia", "Aorta", "Heart Failure", "Hypertension"], "finished_at": "…" }
  ],
  "cases": [
    { "id": "d8e1…", "mode": "teaching", "level": "easy", "score": 69, "max_score": 69, "percent": 100,
      "outcome": "Inferior STEMI reperfused by primary PCI. VF after reperfusion required 1 shock(s). Day-3 papillary muscle rupture with acute MR was managed.",
      "started_at": "…", "finished_at": "…" }
  ]
}
```

### `POST /case/{id}/resume`. Screen: Home → Case screen
No body. Returns the **same object as `/case/start`** (a `CaseStage`), at the stage where the student stopped. This works after a server restart too.
Errors: 400 `"This case is finished; open its review instead"`, 404.

---

## 5. Placement test

10 questions. They are adaptive: the next question gets harder after a right answer and easier after a wrong one. The answer key is **never** sent until the end.

### `POST /placement/start`. Screen: Placement test (first question)
Body: `{}` (or none).
```json
{
  "session_id": "57fb329bcb3a4f8c860cd6df2810df7b",
  "question": {
    "index": 0, "total": 10,
    "stem": "A patient is being assessed in the CHD clinic. Which statement is correct?",
    "options": ["Wrong statement A", "Wrong statement C", "Correct statement", "Wrong statement B"],
    "difficulty_hint": null
  }
}
```
Keep `session_id`: it is the **placement id**. Show "Question `index + 1` of `total`". With a real model, each question can take a few seconds, so show a loading state.

### `POST /placement/answer`. Screen: Placement test (next question) / Placement result
Sends `{ "session_id": "57fb…", "choice": 2 }`, where `choice` is the index (0-3) of the clicked option.

Not finished yet: you get the next question.
```json
{ "session_id": "57fb…", "finished": false,
  "question": { "index": 1, "total": 10, "stem": "…", "options": ["…", "…", "…", "…"], "difficulty_hint": null },
  "level": null, "score_percent": null, "weak_topics": null, "review": null }
```
After the 10th answer: `finished: true`. Show the **Placement result** screen.
```json
{
  "session_id": "57fb…", "finished": true, "question": null,
  "level": "easy", "score_percent": 33,
  "weak_topics": ["CHD", "Arrhythmia", "Aorta", "Heart Failure", "Hypertension"],
  "review": [
    { "question": "A patient is being assessed in the CHD clinic. Which statement is correct?",
      "options": ["Wrong statement A", "Wrong statement C", "Correct statement", "Wrong statement B"],
      "your_answer": 3, "correct_index": 2, "correct": false,
      "explanation": "Because the CHD lecture says so.", "lecture": "CHD lecture, p.9" }
  ]
}
```
Errors: 400 (`"Placement already finished"`, `"Current question already answered"`), 404, 422 (`choice` not 0-3), 503 (real AI failed: offer "Try again").

---

## 6. Starting a case

### `POST /case/start`. Screen: Mode choice
```json
{ "placement_id": "57fb…", "mode": "teaching" }
```
| Field | |
|---|---|
| `placement_id` | the finished placement test. The level and weak topics come from it |
| `mode` | `"teaching"` or `"exam"` |
| `level` | optional, `"easy"`/`"medium"`/`"hard"`. Use it to skip placement or override the level ("Choose a level" button, or testing) |
| `hidden_stroke` | testing only. Leave it out |

You must send `placement_id` (of a **finished** test) or `level`. Otherwise you get 400 `"Finish the placement test first, or pass an explicit level (easy/medium/hard)."`

The response's **`session_id` is the case id**. It is new and different from the placement id. Use it for every `/case/{id}/…` call. One placement test can start many cases.

Response (`CaseStage`), the main object of the Case screen:
```json
{
  "session_id": "d8e1e390bb864553b3905fe499329818",
  "mode": "teaching", "level": "easy",
  "clock": "03:00", "minutes_since_arrival": 0,
  "vitals": { "hr": 92, "bp": "138/86", "rr": 20, "spo2": 96, "temp": 36.8, "rhythm": "Sinus",
              "trend": { "hr": "steady", "sys": "steady", "rr": "steady", "spo2": "steady" } },
  "score": 0, "max_so_far": 12,
  "complete": false,
  "stage": {
    "stage_id": "triage", "title": "First contact: assessment", "kind": "orders",
    "phase": "Emergency department, 03:00",
    "narrative": "03:00. Mr. Adel, 58, diabetic, hypertensive and a 20-a-day smoker, arrives with central crushing chest pain …",
    "hint": "Which lecture principle applies here?",
    "prompt": "Search for the tests and questions you want, one at a time. Each one costs time and your budget is limited.",
    "options": [],
    "budget_total": 8, "budget_left": 8,
    "min_select": 1, "max_select": null,
    "justification_prompt": null,
    "llm_used": true
  },
  "review": null
}
```

### Case screen layout
- **Header:** `clock`, `phase`, and in Teaching mode `score` / `max_so_far` (*"running score vs maximum so far"*).
- **Vitals panel:** `vitals`. `trend` says `"up"`, `"down"` or `"steady"` for hr, sys, rr and spo2 (show arrows). Vitals change as time passes.
- **Story:** `stage.title`, `stage.narrative`, and `stage.hint` if not null (Teaching only).
- **Question:** `stage.prompt`. The input depends on **`stage.kind`**:

| `stage.kind` | Input | What to send to `/submit` |
|---|---|---|
| `"orders"` | **Test search box** + order button (no visible list, `options` is empty) | order tests one by one with `/order`, then `{ "selected": [] }` to finish |
| `"single"` | **Pick one** (radio buttons from `options`) | `{ "selected": ["ppci"] }`, exactly one id |
| `"multi"` | **Select all that apply** (checkboxes) | `{ "selected": ["aspirin300", "clopidogrel600", "ufh"] }`, at least `min_select`, at most `max_select` (null = no limit) |
| `"rank"` | **Ranking** (drag to reorder) | `{ "selected": ["r_echo", "r_o2", "…"] }`: **every** option id, in the student's order, first to last |
| `"info"` | text only + "Continue" | `{ "selected": [] }` (not used in Case 1 yet) |

- **Justification:** if `stage.justification_prompt` is not null, show a text box (2-3 lines) with that prompt and send it together with the answer:
  `{ "selected": ["ppci"], "justification": "Primary PCI is available on site within 120 minutes, so it beats lysis." }`
  It is scored 0-2 by the AI and **never changes the branch**. It may be empty, but then it scores 0.
- `options` are shuffled on purpose. Show them in the order you get them.
- `llm_used` says whether the AI wrote the narrative (`false` = the case's own text was used). You can ignore it.

---

## 7. Ordering tests (`kind: "orders"`)

### `GET /case/{id}/search?q=tro`. Screen: Test search box
There is **no list of tests**: the student must type. Call this as they type (debounce ~250 ms, `q` at least 1 character). Fewer than 2 letters returns `[]`. Tests already ordered are not returned. You get at most 8 results.
```json
[ { "id": "ecg", "label": "12-lead ECG" },
  { "id": "troponin", "label": "Troponin" },
  { "id": "lysis_screen", "label": "Screen for fibrinolysis contraindications (stroke, bleeding, surgery, trauma)" } ]
```
Error: 400 `"Search is only available on order stages"`.

### `POST /case/{id}/order`. Screen: Order test
Sends `{ "option_id": "troponin" }`. Order **one test at a time**. Each test costs time (the clock moves), and the budget is 8 tests.

Teaching mode:
```json
{
  "session_id": "d8e1…", "mode": "teaching", "level": "easy",
  "clock": "03:03", "minutes_since_arrival": 3,
  "vitals": { "hr": 92, "bp": "138/86", "…": "…" },
  "score": 3, "max_so_far": 12, "complete": false,
  "result": "Sample sent. Result expected in about 60 min.",
  "budget_left": 7,
  "grading": { "label": "Troponin", "grade": "Ideal", "points": 3,
               "feedback": "Confirms myocardial necrosis …, but with ST elevation you do not wait for it.",
               "ideal_better": null }
}
```
Exam mode: the same, but `score`, `max_so_far` and `grading` are `null`:
```json
{ "…": "…", "score": null, "max_so_far": null,
  "result": "ST elevation in II, III, aVF with reciprocal ST depression in I and aVL: inferior STEMI.",
  "budget_left": 7, "grading": null }
```
- Show `result` right away. Some results arrive later: troponin says *"Result expected in about 60 min"*. The patient file shows it as `pending` until the clock passes that time.
- `grade` is one of `"Ideal"`, `"Acceptable"`, `"Not useful"`, `"Harmful"`. Points are +3 / +1 / -1 / -3. `ideal_better` (for Acceptable) explains why the ideal choice is better.
- When the student is done ordering: `POST /case/{id}/submit` with `{ "selected": [] }`.

Errors (400): `"Already ordered"`, `"Unknown order: x"`, `"Order budget for this stage is used up"`, `"Order at least one test before finishing this stage"` (on submit).

---

## 8. Submitting an answer

### `POST /case/{id}/submit`. Screens: Pick one / Select all / Ranking / Justification / finish ordering
Body: `{ "selected": [...], "justification": "..." }` (see the table in section 6).

The response has the **result of the move** (`move`) and the **next stage** (`stage`). Show the move feedback, then the next stage.

Teaching mode (after the reperfusion decision with a justification):
```json
{
  "session_id": "d8e1…", "mode": "teaching", "level": "easy",
  "clock": "04:01", "minutes_since_arrival": 61,
  "vitals": { "hr": 0, "bp": "0/0", "rr": 0, "spo2": 70, "temp": 36.8, "rhythm": "VF", "trend": { "…": "…" } },
  "score": 24, "max_so_far": 27, "complete": false,
  "move": {
    "stage": "Reperfusion strategy", "points": 3, "max_points": 3,
    "items": [
      { "label": "Primary PCI (activate the cath lab / arrange transfer)", "grade": "Ideal", "points": 3,
        "feedback": "Primary PCI is the preferred reperfusion when it can be done in under 120 minutes.",
        "ideal_better": null, "citations": ["IHD lecture, p.16"], "missed": false }
    ],
    "consequence": null,
    "justification_feedback": "Good reasoning."
  },
  "stage": { "stage_id": "vf", "title": "Complication: ventricular fibrillation", "kind": "single",
             "prompt": "Choose ONE immediate action.",
             "options": [ { "id": "vf_defib", "label": "CPR and immediate defibrillation" }, "…" ], "…": "…" },
  "review": null
}
```
- `items` with `missed: true` are ideal choices the student **did not** pick (-1 each). Show them as "You missed: …".
- `consequence` is what happened to the patient because of the choice. Harmful choices lead to a complication to manage, not "Game Over". Show it clearly.
- `citations` are lecture pages ("IHD lecture, p.16").

Exam mode:
```json
{
  "…": "…", "score": null, "max_so_far": null, "complete": false,
  "move": { "stage": "First contact: assessment", "recorded": ["12-lead ECG"], "consequence": null,
            "note": "Answer recorded. Grades are shown in the final review." },
  "stage": { "stage_id": "loading", "kind": "multi", "hint": null, "…": "…" },
  "review": null
}
```

**Last move:** `complete: true`, `stage: null`, and `review` holds the final review (section 10). The score is now shown in both modes.

Errors (400): `"Choose exactly one option"`, `"Select at least 1"`, `"Ranking must include every item exactly once"`, `"Duplicate selections"`, `"Unknown option: x"`, `"Case already completed"`.

### `GET /case/{id}`
Returns the current state (`CaseStage`). Use it when the case screen is reloaded (F5). If the case is complete, `stage` is `null` and `review` is filled.

---

## 9. Patient file

### `GET /case/{id}/patient-file`. Screen: Patient file (a side panel or tab, read-only)
Everything seen and done so far. **No grades, no points**, in both modes.
```json
{
  "clock": "03:03", "minutes_since_arrival": 3,
  "vitals": { "hr": 92, "bp": "138/86", "rr": 20, "spo2": 96, "temp": 36.8, "rhythm": "Sinus", "trend": { "…": "…" } },
  "results": [
    { "test": "Troponin", "ordered_at_min": 0, "status": "pending", "result": "Pending (expected at +60 min)" }
  ],
  "actions": ["[+0 min] Ordered: Troponin"]
}
```
`status` is `"pending"` or `"resulted"`. Fetch the file again after each move, because pending results become ready as the clock moves.

---

## 10. Final review

### `GET /case/{id}/review`. Screen: Final review
The same object as `review` in the last `/submit` response. Use this endpoint to open the review later (from Home).
```json
{
  "final_score": 69, "maximum": 69, "percent": 100,
  "justification_score": 2, "justification_max": 2,
  "outcome": "Inferior STEMI reperfused by primary PCI. VF after reperfusion required 1 shock(s). Day-3 papillary muscle rupture with acute MR was managed.",
  "moves": [
    {
      "stage": "Reperfusion strategy",
      "your_choices": [ { "label": "Primary PCI …", "grade": "Ideal", "points": 3, "feedback": "…",
                          "ideal_better": null, "citations": ["IHD lecture, p.16"], "missed": false } ],
      "ideal_path": ["Primary PCI (activate the cath lab / arrange transfer)"],
      "ideal_reasons": [{ "label": "Primary PCI (activate the cath lab / arrange transfer)", "why": "Primary PCI is the preferred reperfusion when it can be done in under 120 minutes.", "citations": ["IHD lecture, p.16"] }],
      "points": 3, "max_points": 3,
      "consequence": null,
      "justification": { "text": "Primary PCI is available on site …", "score": 2, "comment": "Good reasoning." }
    }
  ]
}
```
Show it move by move: **the student's choices next to `ideal_path`**. For Exam mode this is the first time grades are shown.
Error: 400 `"The review is available when the case is complete"`.

---

## 11. System

### `GET /health`
No login needed.
```json
{ "ok": true, "database": true, "fake_llm": true, "llm_configured": true,
  "model": "fake", "fallback_model": null, "lecture_chunks": 354 }
```
You can show a small "FAKE AI" badge in development when `fake_llm` is true.

---

## 12. Notes and limits
- Dates are ISO 8601 in UTC (`…Z`). Format them in the browser's time zone.
- Ids are opaque strings. Don't parse them.
- An unfinished **placement test** cannot be resumed yet (there is no "get current question" call in the AI part). Start a new one instead.
- If the API changes, I run `Regenerate Types.bat` and send you the new `api-types.ts`. TypeScript will then show you what changed.
