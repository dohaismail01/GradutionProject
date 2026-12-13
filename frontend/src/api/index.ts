// Friendly names for the generated types + a tiny fetch helper.
// api-types.ts is GENERATED (run "Regenerate Types.bat"); this file is hand-written and stable.
import type { components } from "./api-types";

type S = components["schemas"];

export type User = S["UserOut"];
export type RegisterRequest = S["RegisterReq"];
export type LoginRequest = S["LoginReq"];
export type Health = S["HealthOut"];

export type PlacementStart = S["PlacementStartOut"];
export type PlacementAnswerRequest = S["PlacementAnswerReq"];
export type PlacementAnswer = S["PlacementAnswerOut"];
export type PlacementQuestion = S["PlacementQuestionOut"];
export type PlacementReviewItem = S["PlacementReviewItem"];

export type CaseStartRequest = S["CaseStartReq"];
export type CaseStage = S["CaseStageOut"]; // POST /case/start, GET /case/{id}, POST /case/{id}/resume
export type Stage = S["StageView"];
export type StageKind = Stage["kind"]; // "orders" | "multi" | "single" | "rank" | "info"
export type Option = S["OptionView"];
export type Vitals = S["VitalsView"];
export type OrderRequest = S["OrderReq"];
export type OrderResult = S["OrderOut"];
export type SubmitRequest = S["Answer"];
export type SubmitResult = S["SubmitOut"];
export type TeachingMove = S["TeachingMove"];
export type ExamMove = S["ExamMove"];
export type MoveItem = S["MoveItem"];
export type FinalReview = S["FinalReview"];
export type PatientFile = S["PatientFile"];

export type MySessions = S["MySessions"];
export type SessionSummary = S["SessionSummary"];
export type MyHistory = S["MyHistory"];

/** Teaching moves have graded `items`; Exam moves only have `recorded` labels. */
export function isTeachingMove(m: TeachingMove | ExamMove): m is TeachingMove {
  return "items" in m;
}

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : `HTTP ${status}`);
  }
}

// Same-origin "/api" in production builds (Vercel routes /api/* to the backend service).
// In `npm run dev` it defaults to the local backend; override with VITE_API_URL (e.g. "/api" under `vercel dev`).
export const API_URL: string =
  import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "http://localhost:8000" : "/api");

/** fetch wrapper: sends the login cookie, parses JSON, throws ApiError on 4xx/5xx. */
export async function api<T>(path: string, init: { method?: "GET" | "POST"; body?: unknown } = {}): Promise<T> {
  const res = await fetch(API_URL + path, {
    method: init.method ?? (init.body === undefined ? "GET" : "POST"),
    credentials: "include", // REQUIRED: the login is an httpOnly cookie
    headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
    body: init.body === undefined ? undefined : JSON.stringify(init.body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? data);
  return data as T;
}
