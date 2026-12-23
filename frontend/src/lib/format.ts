export type Level = "easy" | "medium" | "hard";
export type Mode = "teaching" | "exam";

export const levelLabel = (l?: string | null) => (l ? l[0].toUpperCase() + l.slice(1) : "");
export const modeLabel = (m?: string | null) => (m === "exam" ? "Exam" : m === "teaching" ? "Teaching" : "");

export const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : "0");

/** A plain number with a proper minus sign. */
export const plain = (n: number) => (n < 0 ? `−${Math.abs(n)}` : String(n));

export function fmtDate(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** The day only, for places with little room. */
export function fmtDay(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString(undefined, { dateStyle: "medium" });
}
