# Clinical Exam Trainer: frontend

React + TypeScript (Vite). It talks to the backend API in `../clinical_trainer` (Farah and the backend folder).

## Run it

1. Start the backend: double-click `Run Backend.bat` in the backend folder. It runs in fake-AI mode at http://localhost:8000.
2. In this folder:
   ```bash
   npm install
   npm run dev
   ```
3. Open **http://localhost:5173**. Use `localhost`, not `127.0.0.1`: the login cookie and the backend's CORS list only allow `localhost`.

Needs Node 20.19 or newer. The dev server must stay on port 5173 (it fails instead of moving to another port, on purpose).

Other commands: `npm run build` (typecheck + production build), `npm run lint`.

## Screens and the calls they use

| Screen | File | Calls |
|---|---|---|
| Login, Register | `pages/Login.tsx`, `pages/Register.tsx` | `/auth/login`, `/auth/register`, `/auth/me` |
| Home (continue, start, results) | `pages/Home.tsx` | `/me/sessions`, `/me/history`, `/case/{id}/resume` |
| Placement test | `pages/Placement.tsx` | `/placement/start`, `/placement/answer` |
| Placement result | `pages/PlacementResult.tsx` | last `/placement/answer` response |
| Mode choice (and optional level) | `pages/ModeChoice.tsx` | `/me/history`, `/case/start` |
| Case: clock, vitals, story, task | `pages/Case.tsx`, `components/VitalsMonitor.tsx` | `/case/{id}`, `/order`, `/submit` |
| Test search box | `components/TestSearch.tsx` | `/case/{id}/search?q=` |
| Pick one, select all, ranking, justification | `components/StageInputs.tsx` | `/case/{id}/submit` |
| Teaching feedback, Exam "recorded" card | `components/MoveReview.tsx` | from the `/submit` response |
| Score bar | `components/ScoreBar.tsx` | `score`, `max_so_far` |
| Patient file | `components/PatientFileDialog.tsx` | `/case/{id}/patient-file` |
| Final review | `pages/Review.tsx` | `/case/{id}/review` |

`src/api/` holds the two contract files from the backend (`api-types.ts`, `index.ts`). `src/lib/call.ts` wraps every request (login-expired handling, readable error messages).

## How the rules from the case file are met

- **No visible test list.** The search box shows results only after 2 letters; orders are placed one at a time and the result shows before the next one.
- **No Back button.** There is no back control, and the browser's Back button is blocked while a case is open (`useBlocker` in `Case.tsx`). Leaving through the header link is allowed: the case is saved and "Continue case" resumes it.
- **Exam mode shows no grade, points or feedback** until the final review. The screens render only what the API sends; nothing is graded in the browser.
- **Consequences** are shown in a red-edged box after the move; the monitor turns to alarm (VF, no pulse, SpO2 below 90).
- **Patient file** never shows grades.

## If the backend API changes

Get the new `api-types.ts` (and `index.ts` if it changed), copy them into `src/api/`, and run `npx tsc -b`. TypeScript lists every screen that needs updating.

## Known limits

- An unfinished placement test cannot be resumed (the backend has no call for it). Refreshing it returns to Home.
- If the page is reloaded while the move feedback is open, the feedback comes back. The list of tests shown above the search box does not; the patient file still has everything.
- `doctor_gender` is collected at registration because the API requires it. Nothing else in the backend reads it yet.
