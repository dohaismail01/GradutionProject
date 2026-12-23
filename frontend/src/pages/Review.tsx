import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { FinalReview, MoveItem } from "../api";
import { ErrorNote, GradeBadge, Loading } from "../components/Bits";
import { call, errorMessage, isStatus } from "../lib/call";
import { plain } from "../lib/format";
import { readStage, toRevise, type IdealStep, type Move, type StagePath } from "../lib/reviewPath";

const points = (n: number) => `${n} ${n === 1 ? "point" : "points"}`;
const things = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export default function Review() {
  const { id = "" } = useParams();
  const [r, setR] = useState<FinalReview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [onlyLost, setOnlyLost] = useState(false);
  const [allTopics, setAllTopics] = useState(false);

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

  const stages = r.moves.map((m, i) => ({ m, no: i + 1, path: readStage(m) }));
  const lostStages = stages.filter((s) => s.path.lost > 0);
  const worst = lostStages.reduce<(typeof stages)[number] | null>((a, b) => (!a || b.path.lost > a.path.lost ? b : a), null);
  const choices = r.moves.flatMap((m) => m.your_choices);
  const missed = choices.filter((c) => c.missed).length;
  const harmful = choices.filter((c) => !c.missed && c.grade === "Harmful").length;
  const topics = toRevise(r.moves);
  const toRead = topics.reduce((n, t) => n + t.items.length, 0);
  const long = toRead > 10; // show three lines per lecture first
  const shown = onlyLost ? lostStages : stages;

  function goTo(no: number) {
    setOnlyLost(false);
    requestAnimationFrame(() => {
      const el = document.getElementById(`stage-${no}`);
      el?.scrollIntoView({ block: "start" });
      el?.focus({ preventScroll: true });
    });
  }

  return (
    <div className="final">
      <header className="final-hero">
        <div>
          <h1>Final review</h1>
          <p className="final-num">{plain(Math.round(r.percent))}%</p>
          <p>{plain(r.final_score)} of {points(r.maximum)}</p>
        </div>
        <div className="final-say">
          <p className="final-headline">
            {worst ? <>You lost the most points at <strong>{worst.m.stage}</strong>.</> : "You followed the ideal path at every stage."}
          </p>
          {(missed > 0 || harmful > 0) && (
            <p>
              You missed {things(missed, "ideal step", "ideal steps")}
              {harmful > 0 ? ` and made ${things(harmful, "harmful choice", "harmful choices")}.` : "."}
            </p>
          )}
          <div className="next-actions">
            <Link className="btn btn-light" to="/case/new">Start another case</Link>
            <Link className="btn btn-ghost" to="/">Back to home</Link>
          </div>
        </div>
      </header>

      <div className="home-grid">
        <div className="review-left">
          <section className="panel" aria-labelledby="lost-h">
            <h2 id="lost-h">{lostStages.length > 0 ? "Where you lost points" : "Your points at each stage"}</h2>
            <ol className="losses">
              {stages.map(({ m, no, path }) => (
                <li key={no}>
                  <button type="button" onClick={() => goTo(no)}>
                    <span className="loss-name">{no}. {m.stage}</span>
                    <span className={path.lost > 0 ? "loss-num" : "loss-num is-full"}>{path.lost > 0 ? `${path.lost} lost` : m.max_points > 0 ? "Full points" : "Not scored"}</span>
                    <span className="loss-bar" aria-hidden="true">
                      <span style={{ width: `${m.max_points > 0 ? Math.max(0, (100 * m.points) / m.max_points) : 100}%` }} />
                    </span>
                    <span className="sr-only">{plain(m.points)} of {points(m.max_points)}. Go to this stage</span>
                  </button>
                </li>
              ))}
            </ol>
            <p className="loss-key"><i className="is-kept" />Points you earned <i className="is-lost" />Points you lost</p>
          </section>
          <section className="panel ending" aria-labelledby="end-h">
            <h2 id="end-h">How the case ended</h2>
            <p>{r.outcome ?? "No summary was saved for this case."}</p>
            {r.justification_max > 0 && <p className="level-from">Your written reasoning: <strong>{r.justification_score} of {r.justification_max}</strong>. This is scored apart from your points.</p>}
          </section>
        </div>

        <section className="panel" aria-labelledby="revise-h">
          <h2 id="revise-h">What to revise</h2>
          {topics.length === 0 ? (
            <p className="level-from">{lostStages.length === 0 ? "Nothing to revise from this case. Well done." : "No lecture pages were linked to these mistakes. Read the reasons below."}</p>
          ) : (
            <ul className="revise">
              {topics.map((t) => (
                <li key={t.lecture}>
                  <h3>{t.lecture} lecture</h3>
                  <ul>
                    {(long && !allTopics ? t.items.slice(0, 3) : t.items).map((i) => <li key={i.label}><span><b className={i.note === "Missed" ? "is-missed" : "is-chosen"}>{i.note}:</b> {i.label}</span>{i.page && <span className="revise-page">p. {i.page}</span>}</li>)}
                  </ul>
                </li>
              ))}
            </ul>
          )}
          {long && (
            <button type="button" className="btn btn-quiet rows-more" aria-expanded={allTopics} onClick={() => setAllTopics(!allTopics)}>
              {allTopics ? "Show fewer" : `Show all ${toRead} points to revise`}
            </button>
          )}
        </section>
      </div>

      <section className="block" aria-labelledby="path-h">
        <div className="path-top">
          <div>
            <h2 id="path-h">The ideal path, and why</h2>
            <p className="result-once">The best choice at each stage of your case, with the reason. The mark shows whether you did it.</p>
          </div>
          {lostStages.length > 0 && lostStages.length < stages.length && (
            <div className="switch" role="group" aria-label="Stages to show">
              <button type="button" aria-pressed={!onlyLost} onClick={() => setOnlyLost(false)}>All stages</button>
              <button type="button" aria-pressed={onlyLost} onClick={() => setOnlyLost(true)}>Only my mistakes</button>
            </div>
          )}
        </div>
        <ol className="path">
          {shown.map((s) => <Stage key={s.no} {...s} />)}
        </ol>
      </section>
    </div>
  );
}

function Stage({ m, no, path }: { m: Move; no: number; path: StagePath }) {
  return (
    <li id={`stage-${no}`} className={`path-stage${path.lost > 0 ? " is-lost" : ""}`} tabIndex={-1}>
      <span className="path-no" aria-hidden="true">{no}</span>
      <div className="path-card">
        <header>
          <h3>{m.stage}</h3>
          <p>{plain(m.points)} of {points(m.max_points)}</p>
        </header>

        {path.ranking && <Ranking {...path.ranking} />}
        {path.steps.length > 0 && <ul className="steps">{path.steps.map((s) => <Step key={s.label} s={s} />)}</ul>}
        {!path.ranking && path.steps.length === 0 && <p className="field-hint">No ideal choice was available at this stage.</p>}

        {path.others.length > 0 && (
          <div className="instead">
            <h4>{path.steps.some((s) => s.status !== "done") ? "What you chose instead" : "What you also chose"}</h4>
            <ul>{path.others.map((c, i) => <Other key={`${c.label}-${i}`} c={c} />)}</ul>
          </div>
        )}
        {m.consequence && (
          <div className="stage-consequence">
            <h4>What happened to the patient</h4>
            <p>{m.consequence}</p>
          </div>
        )}
        {m.justification && (
          <div className="stage-reasoning">
            <h4>Your reasoning{m.justification.score != null && `, scored ${m.justification.score}`}</h4>
            <blockquote>{m.justification.text || "You left this blank."}</blockquote>
            {m.justification.comment && <p>{m.justification.comment}</p>}
          </div>
        )}
      </div>
    </li>
  );
}

const STATUS = {
  done: { text: "You did this", sign: "M3 8.5L6.5 12L13 4.5" },
  missed: { text: "You missed this", sign: "M8 3.5V9M8 12.4V12.5" },
  other: { text: "You chose something else", sign: "M4 4L12 12M12 4L4 12" },
};

function Step({ s }: { s: IdealStep }) {
  return (
    <li className={`step is-${s.status}`}>
      <svg className="sign" viewBox="0 0 16 16" aria-hidden="true"><path d={STATUS[s.status].sign} /></svg>
      <div>
        <p className="step-name">{s.label}</p>
        <p className="step-status">{STATUS[s.status].text}</p>
        {s.why ? <p className="step-why"><strong>Why:</strong> {s.why}</p> : <p className="step-why">This case was finished before reasons were saved. Read why your own choice was wrong below.</p>}
        {s.citations.length > 0 && <p className="step-read">Read: {s.citations.join("; ")}</p>}
      </div>
    </li>
  );
}

function Other({ c }: { c: MoveItem }) {
  return (
    <li>
      <p className="other-head"><GradeBadge grade={c.grade} /><strong>{c.label}</strong></p>
      <p>{c.feedback}</p>
      {c.ideal_better && <p className="other-better"><strong>Why the ideal choice is better:</strong> {c.ideal_better}</p>}
      {c.citations.length > 0 && <p className="step-read">Read: {c.citations.join("; ")}</p>}
    </li>
  );
}

function Ranking({ yours, ideal, item }: NonNullable<StagePath["ranking"]>) {
  const same = yours.every((y, i) => y === ideal[i]);
  return (
    <div className="order-compare">
      <div>
        <h4>Ideal order</h4>
        <ol>{ideal.map((x, i) => <li key={x}><span>{i + 1}</span>{x}</li>)}</ol>
      </div>
      {!same && (
        <div>
          <h4>Your order</h4>
          <ol>
            {yours.map((x, i) => (
              <li key={x} className={x === ideal[i] ? undefined : "is-off"}><span>{i + 1}</span>{x}{x !== ideal[i] && <em>should be {ideal.indexOf(x) + 1}</em>}</li>
            ))}
          </ol>
        </div>
      )}
      <p className="order-note">{same ? "You had every step in the right order." : item.feedback.replace(/ Ideal order: .*$/, "")}{item.citations.length > 0 && <span className="step-read"> Read: {item.citations.join("; ")}</span>}</p>
    </div>
  );
}
