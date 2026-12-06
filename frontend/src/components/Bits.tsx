import type { ReactNode } from "react";

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="loading" role="status">
      <span className="loading-dot" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorNote({ children, onRetry }: { children: ReactNode; onRetry?: () => void }) {
  return (
    <div className="note note-error" role="alert">
      <p>{children}</p>
      {onRetry && <button className="btn btn-line" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export type Grade = "Ideal" | "Acceptable" | "Not useful" | "Harmful";

const GRADE_CLASS: Record<Grade, string> = {
  Ideal: "g-ideal",
  Acceptable: "g-acceptable",
  "Not useful": "g-notuseful",
  Harmful: "g-harmful",
};
export const gradeClass = (g: Grade) => GRADE_CLASS[g];

export function GradeBadge({ grade }: { grade: Grade }) {
  return <span className={`grade ${gradeClass(grade)}`}>{grade}</span>;
}

export function Chip({ children }: { children: ReactNode }) {
  return <span className="chip">{children}</span>;
}
