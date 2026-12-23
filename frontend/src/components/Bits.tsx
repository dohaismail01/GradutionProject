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

const GRADE_SIGN: Record<Grade | "Missed", string> = {
  Ideal: "M3 8.5L6.5 12L13 4.5",
  Acceptable: "M2.5 9C4.5 5.5 6.5 5.5 8 8S11.5 10.5 13.5 7",
  "Not useful": "M3.5 8H12.5",
  Harmful: "M4 4L12 12M12 4L4 12",
  Missed: "M8 3.5V9M8 12.4V12.5",
};

/** The grade as a word with its own sign, so it never depends on colour alone. */
export function GradeBadge({ grade }: { grade: Grade | "Missed" }) {
  return (
    <span className={`grade ${grade === "Missed" ? "g-missed" : gradeClass(grade)}`}>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d={GRADE_SIGN[grade]} /></svg>
      {grade}
    </span>
  );
}

export function Chip({ children }: { children: ReactNode }) {
  return <span className="chip">{children}</span>;
}
