import { useMemo, type CSSProperties } from "react";
import type { Vitals } from "../api";
import { buildTrace, traceKind } from "../lib/rhythm";

/** The moving line on the monitor. It shows rhythm and rate only; it is not an ECG to diagnose from. */
export function HeartTrace({ vitals, paused }: { vitals: Vitals; paused: boolean }) {
  const { hr, rhythm } = vitals;
  const kind = traceKind({ hr, rhythm });
  const trace = useMemo(() => (kind ? buildTrace(kind, hr) : null), [kind, hr]);
  if (!trace) return null;

  const style = { "--loop": `${-trace.loop}px`, animationDuration: `${trace.seconds}s` } as CSSProperties;
  return (
    <div className="trace-window" aria-hidden="true">
      <svg key={`${kind}-${hr}`} className={paused ? "is-paused" : undefined} style={style} width={trace.width} height="52" viewBox={`0 0 ${trace.width} 52`}>
        <path d={trace.d} />
      </svg>
    </div>
  );
}
