import { Link, Navigate, useLocation } from "react-router-dom";
import type { PlacementAnswer } from "../api";
import { Chip } from "../components/Bits";
import { levelLabel } from "../lib/format";

const LEVEL_NOTE: Record<string, string> = {
  easy: "You will start with the case set in a hospital with a cath lab on site.",
  medium: "You will start with the case set in a district hospital, where the nearest cath lab is hours away.",
  hard: "You will start with the most demanding version of the case.",
};

export default function PlacementResult() {
  const loc = useLocation();
  const r = (loc.state as { result?: PlacementAnswer } | null)?.result;
  if (!r || !r.finished || !r.level) return <Navigate to="/" replace />;
  const review = r.review ?? [];
  const right = review.filter((x) => x.correct).length;

  return (
    <div className="result">
      <header className="page-head">
        <p className="eyebrow-plain">Placement result</p>
        <h1>{levelLabel(r.level)} level</h1>
        <p className="lede">
          {right} of {review.length} answers correct ({Math.round(r.score_percent ?? 0)}%). {LEVEL_NOTE[r.level]}
        </p>
        {r.weak_topics && r.weak_topics.length > 0 && (
          <p className="row-chips"><span className="cites-label">Topics to revise</span>{r.weak_topics.map((t) => <Chip key={t}>{t}</Chip>)}</p>
        )}
        <div className="actions">
          <Link className="btn btn-primary" to={`/case/new?placement=${r.session_id}`}>Choose a mode and start the case</Link>
          <Link className="btn btn-line" to="/">Back to home</Link>
        </div>
      </header>

      <section aria-labelledby="rev-h">
        <h2 id="rev-h">Your answers</h2>
        <ol className="qreview">
          {review.map((q, i) => (
            <li key={i} className={`qr ${q.correct ? "is-right" : "is-wrong"}`}>
              <p className="qr-verdict">{q.correct ? "Correct" : q.your_answer === null ? "Not answered" : "Not correct"}</p>
              <p className="qr-stem">{q.question}</p>
              <ul className="qr-options">
                {q.options.map((o, j) => (
                  <li key={j} className={`${j === q.correct_index ? "is-key" : ""} ${j === q.your_answer ? "is-yours" : ""}`}>
                    <span>{o}</span>
                    {j === q.correct_index && <span className="tag tag-key">Correct answer</span>}
                    {j === q.your_answer && j !== q.correct_index && <span className="tag tag-yours">Your answer</span>}
                  </li>
                ))}
              </ul>
              <p className="qr-why">{q.explanation}</p>
              <p className="cites"><span className="cites-label">In the lectures</span><Chip>{q.lecture}</Chip></p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
