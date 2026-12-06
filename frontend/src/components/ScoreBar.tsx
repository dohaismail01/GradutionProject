import type { Mode } from "../lib/format";

export function ScoreBar({ mode, score, max }: { mode: Mode; score: number | null; max: number | null }) {
  if (mode === "exam" || score === null || max === null) {
    return <p className="score score-hidden">Exam mode: your score appears in the final review.</p>;
  }
  const pct = max > 0 ? Math.max(0, Math.min(100, (score / max) * 100)) : 0;
  return (
    <div className="score" role="group" aria-label="Running score">
      <p className="score-text">
        <strong>{score}</strong> of {max} points so far
      </p>
      <div className="score-track" role="progressbar" aria-valuemin={0} aria-valuemax={max} aria-valuenow={Math.max(0, score)}>
        <div className="score-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
