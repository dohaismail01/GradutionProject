import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { PlacementAnswer, PlacementQuestion, PlacementStart } from "../api";
import { ErrorNote, Loading } from "../components/Bits";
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
    heading.current?.focus();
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

  return (
    <div className="placement">
      <p className="progress-text" id="pq-progress">Question {q.index + 1} of {q.total}</p>
      <div className="segments" role="progressbar" aria-valuemin={1} aria-valuemax={q.total} aria-valuenow={q.index + 1} aria-labelledby="pq-progress">
        {Array.from({ length: q.total }, (_, i) => (
          <span key={i} className={`segment${i < q.index ? " is-done" : i === q.index ? " is-now" : ""}`} />
        ))}
      </div>

      <h1 className="question" tabIndex={-1} ref={heading}>{q.stem}</h1>

      <form onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <fieldset className="choices">
          <legend className="sr-only">Answer options</legend>
          {q.options.map((o, i) => (
            <label key={`${q.index}-${i}`} className={`choice${choice === i ? " is-on" : ""}`}>
              <input type="radio" name={`q${q.index}`} checked={choice === i} onChange={() => setChoice(i)} disabled={busy} />
              <span>{o}</span>
            </label>
          ))}
        </fieldset>
        {err && <ErrorNote>{err}</ErrorNote>}
        <div className="actions">
          <button className="btn btn-primary" type="submit" disabled={choice === null || busy}>
            {busy ? "Checking" : q.index + 1 === q.total ? "Submit and see my level" : "Submit answer"}
          </button>
          {busy && <span className="field-hint">The next question can take a few seconds.</span>}
        </div>
      </form>
    </div>
  );
}
