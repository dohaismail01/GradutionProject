import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { FinalReview } from "../api";
import { ErrorNote, Loading } from "../components/Bits";
import { ItemRow } from "../components/MoveReview";
import { call, errorMessage, isStatus } from "../lib/call";
import { signed } from "../lib/format";

export default function Review() {
  const { id = "" } = useParams();
  const [r, setR] = useState<FinalReview | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    call<FinalReview>(`/case/${id}/review`)
      .then((x) => live && setR(x))
      .catch((e) => live && setErr(isStatus(e, 404) ? "This case was not found. It may belong to another account." : errorMessage(e)));
    return () => {
      live = false;
    };
  }, [id]);

  if (err) return <ErrorNote>{err}</ErrorNote>;
  if (!r) return <Loading label="Preparing your review" />;

  return (
    <div className="final">
      <header className="final-head">
        <h1>Final review</h1>
        <p className="final-score">
          <span className="final-num">{r.final_score < 0 ? `\u2212${Math.abs(r.final_score)}` : r.final_score}</span>
          <span className="final-of"> of {r.maximum} points</span>
          <span className="final-pct">{Math.round(r.percent) < 0 ? `\u2212${Math.abs(Math.round(r.percent))}` : Math.round(r.percent)}%</span>
        </p>
        {r.justification_max > 0 && (
          <p className="final-sub">
            Reasoning: {r.justification_score} of {r.justification_max}. This is scored apart from your points.
          </p>
        )}
        {r.outcome && (
          <div className="callout callout-outcome">
            <h2>How the case ended</h2>
            <p>{r.outcome}</p>
          </div>
        )}
        <div className="actions">
          <Link className="btn btn-primary" to="/case/new">Start another case</Link>
          <Link className="btn btn-line" to="/">Back to home</Link>
        </div>
      </header>

      <section aria-labelledby="moves-h">
        <h2 id="moves-h">Your moves, beside the ideal path</h2>
        <ol className="moves">
          {r.moves.map((m, i) => (
            <li key={`${m.stage}-${i}`} className="move">
              <div className="move-head">
                <h3>{m.stage}</h3>
                <p className="move-pts">{signed(m.points)} of {m.max_points}</p>
              </div>
              <div className="move-cols">
                <div>
                  <h4>What you chose</h4>
                  {m.your_choices.length === 0 ? (
                    <p className="field-hint">No choices recorded.</p>
                  ) : (
                    <ul className="items">
                      {m.your_choices.map((it, j) => <ItemRow key={`${it.label}-${j}`} item={it} />)}
                    </ul>
                  )}
                </div>
                <div>
                  <h4>Ideal path</h4>
                  {m.ideal_path.length === 0 ? (
                    <p className="field-hint">No ideal choice was available at this step.</p>
                  ) : (
                    <ul className="ideal">
                      {m.ideal_path.map((p) => <li key={p}>{p}</li>)}
                    </ul>
                  )}
                </div>
              </div>
              {m.consequence && (
                <div className="callout callout-consequence">
                  <h4>What happened to the patient</h4>
                  <p>{m.consequence}</p>
                </div>
              )}
              {m.justification && (
                <div className="callout callout-reasoning">
                  <h4>Your reasoning, scored {m.justification.score}</h4>
                  <p className="quote">{m.justification.text || "You left this blank."}</p>
                  <p>{m.justification.comment}</p>
                </div>
              )}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
