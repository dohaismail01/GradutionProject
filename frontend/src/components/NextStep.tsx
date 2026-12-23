import { Link } from "react-router-dom";
import type { MyHistory, SessionSummary } from "../api";
import { fmtDate, levelLabel, modeLabel } from "../lib/format";

type Props = {
  unfinished: SessionSummary | undefined;
  placement: MyHistory["placements"][number] | undefined;
  busyId: string | null;
  onResume: (id: string) => void;
};

/** One clear thing to do next: finish the open case, else find a level, else start a case. */
export function NextStep({ unfinished, placement, busyId, onResume }: Props) {
  const step = unfinished ? "resume" : placement ? "case" : "placement";
  return (
    <section className="next" aria-labelledby="next-h">
      <svg className="next-art" viewBox="0 0 600 300" preserveAspectRatio="xMaxYMax meet" aria-hidden="true">
        <path className="next-far" d="M0 300L90 230L150 255L260 150L340 220L600 120V300Z" />
        <path className="next-light" d="M130 300L250 215L285 235L410 60V300Z" />
        <path className="next-dark" d="M410 60L480 160L510 135L600 240V300H410Z" />
        <path className="next-line" d="M60 262H120L145 205L172 290L192 262H200L250 215L285 235L410 60" />
        <circle cx="410" cy="60" r="8" />
      </svg>
      <div className="next-body">
        {step === "resume" && unfinished && (
          <>
            <h2 id="next-h">Continue your case</h2>
            <p>
              You stopped at <strong>{unfinished.progress}</strong>. {levelLabel(unfinished.level)} level, {modeLabel(unfinished.mode)} mode, started {fmtDate(unfinished.started_at)}.
            </p>
          </>
        )}
        {step === "case" && placement && (
          <>
            <h2 id="next-h">Start your next case</h2>
            <p>It starts at your {levelLabel(placement.level)} level, from your last placement test. You can choose a different level.</p>
          </>
        )}
        {step === "placement" && (
          <>
            <h2 id="next-h">Find your starting level</h2>
            <p>Take a placement test of ten questions from the lectures. The result sets your level and shows the topics to revise.</p>
          </>
        )}
        <div className="next-actions">
          {step === "resume" && unfinished && (
            <button className="btn btn-light" disabled={busyId === unfinished.id} onClick={() => onResume(unfinished.id)}>
              {busyId === unfinished.id ? "Opening" : "Continue case"}
            </button>
          )}
          {step === "placement" && <Link className="btn btn-light" to="/placement">Take the placement test</Link>}
          <Link className={step === "case" ? "btn btn-light" : "btn btn-ghost"} to="/case/new">Start a new case</Link>
          {step !== "placement" && <Link className="btn btn-ghost" to="/placement">Placement test</Link>}
        </div>
      </div>
    </section>
  );
}
