import { useState } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import type { PlacementAnswer, PlacementReviewItem } from "../api";
import { SummitArt } from "../components/SetupArt";
import { levelLabel } from "../lib/format";

const LEVEL_NOTE: Record<string, string> = {
  easy: "You will start with the case set in a hospital with a cath lab on site.",
  medium: "You will start with the case set in a district hospital, where the nearest cath lab is hours away.",
  hard: "You will start with the most demanding version of the case.",
};

type Numbered = PlacementReviewItem & { no: number };

export default function PlacementResult() {
  const loc = useLocation();
  const [showRight, setShowRight] = useState(false);
  const r = (loc.state as { result?: PlacementAnswer } | null)?.result;
  if (!r || !r.finished || !r.level) return <Navigate to="/" replace />;

  const review: Numbered[] = (r.review ?? []).map((q, i) => ({ ...q, no: i + 1 }));
  const wrong = review.filter((q) => !q.correct);
  const right = review.filter((q) => q.correct);
  // The server names a topic "IHD", and the lecture of a question "IHD lecture, p.4".
  const topics = (r.weak_topics ?? []).map((name) => ({ name, missed: wrong.filter((q) => q.lecture.startsWith(`${name} lecture`)).length }));

  /** Open the right group first, then go to that question. */
  function goTo(q: Numbered) {
    if (q.correct) setShowRight(true);
    requestAnimationFrame(() => {
      const el = document.getElementById(`answer-${q.no}`);
      el?.scrollIntoView({ block: "start" });
      el?.focus({ preventScroll: true });
    });
  }

  return (
    <div className="result">
      <header className="summit">
        <SummitArt level={r.level} />
        <div className="summit-body">
          <p>You finished the climb. Your level is</p>
          <h1>{levelLabel(r.level)}</h1>
          <p>{LEVEL_NOTE[r.level]}</p>
          <div className="next-actions">
            <Link className="btn btn-light" to={`/case/new?placement=${r.session_id}`}>Set up my case</Link>
            <Link className="btn btn-ghost" to="/">Back to home</Link>
          </div>
        </div>
      </header>

      <div className="home-grid">
        <section className="panel" aria-labelledby="score-h">
          <h2 id="score-h">Your score</h2>
          <p className="score-big">{right.length} <span>of {review.length} correct</span></p>
          <p className="level-from">Your score is <strong>{Math.round(r.score_percent ?? 0)}%</strong>. Harder questions count for more.</p>
          <ol className="marks">
            {review.map((q) => (
              <li key={q.no}>
                <button type="button" className={q.correct ? "mark is-right" : "mark is-wrong"} aria-label={`Question ${q.no}, ${q.correct ? "correct" : "not correct"}. Go to the answer`} onClick={() => goTo(q)}>
                  <Sign ok={q.correct} />
                  <span>{q.no}</span>
                </button>
              </li>
            ))}
          </ol>
        </section>

        <section className="panel" aria-labelledby="topics-h">
          <h2 id="topics-h">Topics to revise</h2>
          {topics.length > 0 ? (
            <ul className="topics topics-count">
              {topics.map((t) => (
                <li key={t.name}>
                  <span>{t.name}</span>
                  {t.missed > 0 && <span className="topics-missed">{t.missed} missed</span>}
                </li>
              ))}
            </ul>
          ) : <p className="level-from">Nothing to revise from this test. Well done.</p>}
        </section>
      </div>

      {review.length > 0 && (
        <section className="block" aria-labelledby="rev-h">
          <h2 id="rev-h">{wrong.length > 0 ? "Learn from these" : "Your answers"}</h2>
          <p className="result-once">Read the explanations now. They are not saved, so you cannot open them again after you leave this page.</p>
          {wrong.length > 0 && <ol className="answers">{wrong.map((q) => <Answer key={q.no} q={q} />)}</ol>}

          {right.length > 0 && (
            <>
              <button type="button" className="btn btn-line answers-more" aria-expanded={showRight} aria-controls="right-answers" onClick={() => setShowRight(!showRight)}>
                {showRight ? "Hide" : "Show"} {right.length === 1 ? "the correct answer" : `the ${right.length} correct answers`}
              </button>
              <ol className="answers" id="right-answers" hidden={!showRight}>{right.map((q) => <Answer key={q.no} q={q} />)}</ol>
            </>
          )}
        </section>
      )}
    </div>
  );
}

function Sign({ ok }: { ok: boolean }) {
  return <svg className="sign" viewBox="0 0 16 16" aria-hidden="true"><path d={ok ? "M3 8.5L6.5 12L13 4.5" : "M4 4L12 12M12 4L4 12"} /></svg>;
}

function Answer({ q }: { q: Numbered }) {
  return (
    <li id={`answer-${q.no}`} className="answer-card" tabIndex={-1}>
      <p className={`answer-verdict ${q.correct ? "is-right" : "is-wrong"}`}>
        <Sign ok={q.correct} />
        Question {q.no}: {q.correct ? "correct" : q.your_answer === null ? "not answered" : "not correct"}
      </p>
      <h3>{q.question}</h3>
      <ul className="answer-options">
        {q.options.map((o, j) => {
          const key = j === q.correct_index;
          const yours = j === q.your_answer;
          return (
            <li key={j} className={key ? "is-key" : yours ? "is-yours" : undefined}>
              <span className="test-letter" aria-hidden="true">{String.fromCharCode(65 + j)}</span>
              <span className="test-text">{o}</span>
              {(key || yours) && <span className="answer-tag">{key ? (yours ? "Your answer, correct" : "Correct answer") : "Your answer"}</span>}
            </li>
          );
        })}
      </ul>
      <div className="answer-why">
        <p>{q.explanation}</p>
        <p className="answer-lecture">Read more: <strong>{q.lecture}</strong></p>
      </div>
    </li>
  );
}
