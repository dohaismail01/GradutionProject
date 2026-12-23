import type { Level, Mode } from "../lib/format";

const PEAKS: Record<Level, { light: string; dark: string; line: string; top: [number, number] }> = {
  easy: { light: "M30 110L82 88L98 92L130 70V110Z", dark: "M130 70L160 90L172 86L215 110H130Z", line: "M30 110L82 88L98 92L130 70", top: [130, 70] },
  medium: { light: "M20 110L70 80L86 86L130 42V110Z", dark: "M130 42L158 72L172 64L222 110H130Z", line: "M20 110L70 80L86 86L130 42", top: [130, 42] },
  hard: { light: "M10 110L58 74L76 82L98 46L108 52L130 14V110Z", dark: "M130 14L152 50L166 40L190 76L202 70L232 110H130Z", line: "M10 110L58 74L76 82L98 46L108 52L130 14", top: [130, 14] },
};

/** The harder the level, the higher the mountain. */
export function LevelArt({ level }: { level: Level }) {
  const p = PEAKS[level];
  return (
    <svg className="level-art" viewBox="0 0 240 110" aria-hidden="true">
      <path className="peak-light" d={p.light} />
      <path className="peak-dark" d={p.dark} />
      <path className="peak-line" d={p.line} />
      <circle className="peak-top" cx={p.top[0]} cy={p.top[1]} r="5" />
    </svg>
  );
}

const MOVES = [40, 120, 200];

/** Teaching: a note under every move. Exam: the moves first, then one review at the end. */
export function ModeArt({ mode }: { mode: Mode }) {
  const end = mode === "exam";
  return (
    <svg className="mode-art" viewBox="0 0 340 92" aria-hidden="true">
      <path className="flow" d={end ? "M40 24H258" : "M40 24H200"} />
      {MOVES.map((x) => (
        <g key={x}>
          {!end && (
            <>
              <path className="flow" d={`M${x} 24V50`} />
              <rect className="flow-note" x={x - 32} y="50" width="64" height="36" rx="6" />
              <path className="flow-text" d={`M${x - 20} 63H${x + 20}M${x - 20} 74H${x + 6}`} />
            </>
          )}
          <circle className="flow-move" cx={x} cy="24" r="13" />
        </g>
      ))}
      {end && (
        <>
          <rect className="flow-note" x="250" y="6" width="80" height="80" rx="6" />
          <path className="flow-text" d="M264 24H316M264 39H316M264 54H316M264 69H296" />
        </>
      )}
    </svg>
  );
}

/** The student's level as a summit: the same peak as on the case setup page, with the climb drawn once. */
export function SummitArt({ level }: { level: Level }) {
  const p = PEAKS[level];
  return (
    <svg className="summit-art" viewBox="0 0 240 110" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
      <path className="next-far" d="M-400 110L-120 84L-40 96L40 62L100 88L190 48L240 74L330 40L700 110Z" />
      <path className="next-light" d={p.light} />
      <path className="next-dark" d={p.dark} />
      <path className="summit-line" pathLength="1" d={p.line} />
      <circle className="summit-dot" cx={p.top[0]} cy={p.top[1]} r="5" />
    </svg>
  );
}
