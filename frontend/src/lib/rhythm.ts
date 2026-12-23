import type { Vitals } from "../api";

export type TraceKind = "sinus" | "vf" | "flat";

/**
 * Which line to draw for a rhythm. The rhythms in the cases are "Sinus", "Sinus tachycardia" and "VF".
 * null = no drawing for this rhythm, so no line is shown: a wrong line would mislead a student.
 */
export function traceKind({ rhythm, hr }: Pick<Vitals, "rhythm" | "hr">): TraceKind | null {
  if (/^(vf\b|ventricular fibrillation)/i.test(rhythm)) return "vf";
  if (/^asystole/i.test(rhythm)) return "flat";
  if (/^sinus/i.test(rhythm) && hr > 0) return "sinus";
  return null;
}

const SPEED = 110; // px per second. It never changes, so a faster heart shows beats closer together.
const MIN_WIDTH = 1500; // wider than the monitor ever gets
const MID = 32;

/** One piece of the line that joins onto itself, repeated far enough to fill the monitor. */
export function buildTrace(kind: TraceKind, hr: number): { d: string; loop: number; width: number; seconds: number } {
  if (kind === "flat") return { d: `M0 ${MID}H${MIN_WIDTH}`, loop: 0, width: MIN_WIDTH, seconds: 1 };

  if (kind === "vf") {
    // Four waves of different lengths, each fitting the loop a whole number of times: irregular, but seamless.
    const loop = 880;
    const y = (x: number) => {
      const wave = (n: number, size: number, shift: number) => size * Math.sin((2 * Math.PI * n * x) / loop + shift);
      return MID + wave(37, 7, 0) + wave(43, 6, 1.3) + wave(29, 5, 2.1) + wave(5, 3, 0.6);
    };
    let d = `M0 ${y(0).toFixed(1)}`;
    const width = loop * (Math.ceil(MIN_WIDTH / loop) + 1);
    for (let x = 4; x <= width; x += 4) d += `L${x} ${y(x).toFixed(1)}`;
    return { d, loop, width, seconds: loop / SPEED };
  }

  // P wave, QRS, T wave, then a flat gap that fills the rest of the beat.
  const loop = (SPEED * 60) / hr;
  const k = Math.min(1, loop / 52); // squeeze the shape only for very fast rates
  const s = (n: number) => (n * k).toFixed(2);
  const beat =
    `h${s(4)}q${s(4)} -7 ${s(8)} 0h${s(4)}l${s(1.5)} 4l${s(3)} -28l${s(3)} 34l${s(2)} -10h${s(6)}q${s(6.5)} -13 ${s(13)} 0` +
    `h${(loop - 44.5 * k).toFixed(2)}`;
  const count = Math.ceil(MIN_WIDTH / loop) + 1;
  return { d: `M0 ${MID}${beat.repeat(count)}`, loop, width: loop * count, seconds: 60 / hr };
}
