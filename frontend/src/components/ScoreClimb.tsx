import { Link } from "react-router-dom";
import type { MyHistory } from "../api";
import { fmtDay, levelLabel, modeLabel } from "../lib/format";

const SHOWN = 10;

/** Case scores in the order they were finished, drawn as a ridge. Every point opens that case's review. */
export function ScoreClimb({ cases }: { cases: MyHistory["cases"] }) {
  const recent = cases.slice(0, SHOWN).reverse(); // the server sends newest first
  const points = recent.map((c, i) => ({
    c,
    pct: Math.round(c.percent),
    x: recent.length === 1 ? 50 : 6 + (88 * i) / (recent.length - 1),
    y: 100 - Math.min(100, Math.max(0, c.percent)),
  }));
  const ridge = points.map((p) => `${p.x} ${p.y}`).join("L");
  const last = points.length - 1;

  return (
    <div className="climb">
      <div className="climb-plot">
        {[100, 50, 0].map((v) => (
          <span key={v} className="climb-grid" style={{ top: `${100 - v}%` }}><span>{v}%</span></span>
        ))}
        {points.length > 1 && (
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <path className="climb-area" d={`M${points[0].x} 100L${ridge}L${points[last].x} 100Z`} />
            <path className="climb-line" d={`M${ridge}`} vectorEffect="non-scaling-stroke" />
          </svg>
        )}
        <ol>
          {points.map((p, i) => (
            <li key={p.c.id} style={{ left: `${p.x}%`, top: `${p.y}%` }} data-side={p.x > 70 ? "left" : p.x < 30 ? "right" : undefined} data-below={p.y < 35 || undefined}>
              <Link to={`/case/${p.c.id}/review`} className="climb-point" aria-label={`${p.pct}%, ${levelLabel(p.c.level)} level, ${modeLabel(p.c.mode)} mode, ${fmtDay(p.c.finished_at)}. Open review`} />
              {i === last && <span className="climb-latest" aria-hidden="true">{p.pct}%</span>}
              <span className="climb-tip" aria-hidden="true">
                <strong>{p.pct}%</strong>
                <span>{levelLabel(p.c.level)} level, {modeLabel(p.c.mode)} mode</span>
                <span>{fmtDay(p.c.finished_at)}</span>
              </span>
            </li>
          ))}
        </ol>
      </div>
      <p className="climb-note">
        {points.length === 1
          ? "This is your first case. Finish another to see your line."
          : `${cases.length > SHOWN ? `Your last ${SHOWN} cases` : `Your ${points.length} cases`}, oldest to newest. Levels can differ, so select a point to see its case.`}
      </p>
    </div>
  );
}
