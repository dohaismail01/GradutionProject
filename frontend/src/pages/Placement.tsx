import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { PlacementAnswer, PlacementQuestion, PlacementStart } from "../api";
import { ErrorNote, Loading } from "../components/Bits";
import { TestClimb } from "../components/TestClimb";
import { call, errorMessage } from "../lib/call";

export default function Placement() {
  const nav = useNavigate();
  const [sid, setSid] = useState<string | null>(null);
  const [q, setQ] = useState<PlacementQuestion | null>(null);
  const [choice, setChoice] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const started = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);

  async function start() {
    setErr(null);
    try {
      const r = await call<PlacementStart>("/placement/start", { body: {} });
      setSid(r.session_id);
      setQ(r.question);
    } catch (e) {
      setErr(errorMessage(e));
    }
  }
  useEffect(() => {
    if (started.current) return; // React runs effects twice in development
    started.current = true;
    void start();
  }, []);

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  }, [q?.index]);

  async function send() {
    if (!sid || choice === null || busy) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await call<PlacementAnswer>("/placement/answer", { body: { session_id: sid, choice } });
      if (r.finished) {
        nav("/placement/result", { replace: true, state: { result: r } });
      } else if (r.question) {
        setQ(r.question);
        setChoice(null);
      }
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!q) {
    return err ? (
      <ErrorNote onRetry={() => { started.current = true; void start(); }}>{err}</ErrorNote>
    ) : (
      <Loading label="Preparing your first question" />
    );
  }

  const last = q.index + 1 === q.total;
  return (
    <div className="placement">
      <div className="test-top">
        <p className="test-count" id="pq-progress">Question {q.index + 1} <span>of {q.total}</span></p>
        <p className="test-goal">{last ? "Last question before your level" : "Your level is at the top"}</p>
      </div>
      <div role="progressbar" aria-valuemin={0} aria-valuemax={q.total} aria-valuenow={q.index} aria-valuetext={`${q.index} of ${q.total} questions answered`} aria-labelledby="pq-progress">
        <TestClimb answered={q.index} total={q.total} waiting={busy} />
      </div>

      <form className="test-card" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <div key={q.index} className="test-question">
          <h1 className="question" tabIndex={-1} ref={heading}>{q.stem}</h1>
          <fieldset className="test-options">
            <legend className="sr-only">Answer options</legend>
            {q.options.map((o, i) => (
              <label key={i} className="test-option">
                <input type="radio" name={`q${q.index}`} checked={choice === i} onChange={() => setChoice(i)} disabled={busy} />
                <span className="test-letter" aria-hidden="true">{String.fromCharCode(65 + i)}</span>
                <span className="test-text">{o}</span>
              </label>
            ))}
          </fieldset>
        </div>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="actions">
          <button className="btn btn-primary" type="submit" disabled={choice === null || busy}>
            {busy ? (last ? "Finding your level" : "Writing the next question") : last ? "Submit and see my level" : "Submit answer"}
          </button>
          <span className="field-hint" role="status">
            {busy ? "This can take a few seconds." : choice === null ? "Choose one answer." : ""}
          </span>
        </div>
      </form>
      {q.index === 0 && <p className="test-note">You see the correct answers at the end. Finish in one go: if you close or reload the page, the test starts again.</p>}
    </div>
  );
}
