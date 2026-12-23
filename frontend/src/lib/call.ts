import { api, ApiError, API_URL } from "../api";

/** Fired when any call (except the /auth ones) answers 401: the login expired. */
export const AUTH_EXPIRED = "auth:expired";

type Init = { method?: "GET" | "POST"; body?: unknown };

/** Every request goes through here: one place for the 401 rule. */
export async function call<T>(path: string, init: Init = {}): Promise<T> {
  try {
    return await api<T>(path, init);
  } catch (e) {
    if (e instanceof ApiError && e.status === 401 && !path.startsWith("/auth/")) {
      window.dispatchEvent(new Event(AUTH_EXPIRED));
    }
    throw e;
  }
}

type ValidationItem = { loc?: (string | number)[]; msg?: string };

const clean = (m: string) => m.replace(/^Value error,\s*/i, "");

/** A message a student can read, from any thrown error. */
export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (typeof e.detail === "string") return e.detail;
    if (Array.isArray(e.detail)) {
      return (e.detail as ValidationItem[]).map((d) => clean(d.msg ?? "Invalid value")).join(" ");
    }
    return `Something went wrong (error ${e.status}).`;
  }
  if (e instanceof TypeError) {
    return `Can't reach the server. Check that the backend is running${API_URL.startsWith("http") ? ` at ${API_URL}` : ""}.`;
  }
  return "Something went wrong. Try again.";
}

/** 422 errors keyed by field name, so each can sit under its own input. */
export function fieldErrors(e: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (e instanceof ApiError && Array.isArray(e.detail)) {
    for (const d of e.detail as ValidationItem[]) {
      const field = d.loc && d.loc.length > 1 ? String(d.loc[1]) : "";
      if (field && !out[field]) out[field] = clean(d.msg ?? "Invalid value");
    }
  }
  return out;
}

export const isStatus = (e: unknown, status: number) => e instanceof ApiError && e.status === status;
