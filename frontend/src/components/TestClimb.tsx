import { useMemo } from "react";

const START = { x: 40, y: 150 };
const TOP = { x: 800, y: 24 };

/** One stop per question, from the foot of the mountain to the summit. Steps vary a little so it looks like rock, not stairs. */
function stops(total: number) {
  return Array.from({ length: total + 1 }, (_, i) => {
    const t = i / total;
    const rock = i === 0 || i === total ? 0 : i % 2 ? 3 : -3;
    return { x: START.x + (TOP.x - START.x) * t, y: START.y + (TOP.y - START.y) * t + rock };
  });
}

/** Shows how many questions are answered. It never shows whether the answers were right. */
export function TestClimb({ answered, total, waiting }: { answered: number; total: number; waiting: boolean }) {
  const { points, lengths, line } = useMemo(() => {
    const points = stops(total);
    const lengths = [0];
    for (let i = 1; i < points.length; i++) {
      lengths.push(lengths[i - 1] + Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y));
    }
    return { points, lengths, line: points.map((p) => `${p.x} ${p.y}`).join("L") };
  }, [total]);
  const here = points[answered];
  const done = lengths[answered] / lengths[total];

  return (
    <svg className={`test-climb${waiting ? " is-waiting" : ""}`} viewBox="0 0 1000 180" aria-hidden="true">
      <path className="tc-far" d="M0 180L0 128L120 96L230 132L420 60L560 110L900 52L1000 84V180Z" />
      <path className="tc-light" d={`M${line}V180H0V166Z`} />
      <path className="tc-dark" d={`M${TOP.x} ${TOP.y}L868 92L896 78L1000 158V180H${TOP.x}Z`} />
      <path className="tc-todo" d={`M${line}`} />
      <path className="tc-done" d={`M${line}`} pathLength="1" style={{ strokeDashoffset: 1 - done }} />
      {points.slice(1).map((p, i) => (
        <circle key={i} className={`tc-stop${i < answered ? " is-done" : ""}`} cx={p.x} cy={p.y} r="6" />
      ))}
      <g className="tc-here" style={{ transform: `translate(${here.x}px, ${here.y}px)` }}>
        <circle className="tc-pulse" r="13" />
        <circle className="tc-dot" r="13" />
      </g>
    </svg>
  );
}
