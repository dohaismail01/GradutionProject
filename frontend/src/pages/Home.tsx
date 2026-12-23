import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { CaseStage, MyHistory, MySessions } from "../api";
import { useAuth } from "../auth/AuthContext";
import { ErrorNote, Loading } from "../components/Bits";
import { NextStep } from "../components/NextStep";
import { ScoreClimb } from "../components/ScoreClimb";
import { call, errorMessage } from "../lib/call";
import { fmtDate, fmtDay, levelLabel, modeLabel } from "../lib/format";

const LEVELS = ["easy", "medium", "hard"] as const;
const FEW = 4; // results shown before "Show all"

export default function Home() {
  const { user } = useAuth();
  const nav = useNavigate();
  const [sessions, setSessions] = useState<MySessions | null>(null);
  const [history, setHistory] = useState<MyHistory | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(() => {
    setErr(null);
    Promise.all([call<MySessions>("/me/sessions"), call<MyHistory>("/me/history")])
      .then(([s, h]) => {
        setSessions(s);
        setHistory(h);
      })
      .catch((e) => setErr(errorMessage(e)));
  }, []);
  useEffect(load, [load]);

  async function resume(id: string) {
    setBusyId(id);
    try {
      const c = await call<CaseStage>(`/case/${id}/resume`, { method: "POST", body: {} });
      nav(`/case/${id}`, { state: { initial: c } });
    } catch (e) {
      setErr(errorMessage(e));
      setBusyId(null);
    }
  }

  const unfinished = sessions?.in_progress.filter((s) => s.kind === "case") ?? [];
  const placement = history?.placements[0];
  const cases = history?.cases ?? [];

  return (
    <div className="home">
      <header className="page-head">
        <h1>Hello, {user?.name.split(" ")[0]}.</h1>
      </header>

      {err && <ErrorNote onRetry={load}>{err}</ErrorNote>}
      {!sessions && !err && <Loading label="Loading your sessions" />}

      {sessions && history && (
        <>
          <NextStep unfinished={unfinished[0]} placement={placement} busyId={busyId} onResume={(id) => void resume(id)} />

          {unfinished.length > 1 && (
            <section className="block" aria-labelledby="open-h">
              <h2 id="open-h">Other open cases</h2>
              <ul className="rows">
                {unfinished.slice(1).map((s) => (
                  <li key={s.id} className="row">
                    <div className="row-main">
                      <p className="row-title">{s.progress}</p>
                      <p className="row-sub">{levelLabel(s.level)} level, {modeLabel(s.mode)} mode. Started {fmtDate(s.started_at)}.</p>
                    </div>
                    <button className="btn btn-line" disabled={busyId === s.id} onClick={() => void resume(s.id)}>
                      {busyId === s.id ? "Opening" : "Continue"}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="home-grid">
            <section className="panel" aria-labelledby="climb-h">
              <h2 id="climb-h">Your case scores</h2>
              {cases.length > 0 ? <ScoreClimb cases={cases} /> : (
                <div className="climb-empty">
                  <svg viewBox="0 0 400 130" aria-hidden="true"><path d="M8 118L90 84L130 98L215 48L250 66L340 12" /><circle cx="340" cy="12" r="6" /></svg>
                  <p>Finish a case and your score appears here. Each new case adds a point to your climb.</p>
                </div>
              )}
            </section>

            <section className="panel" aria-labelledby="level-h">
              <h2 id="level-h">Your level</h2>
              <ol className="levels">
                {LEVELS.map((l) => (
                  <li key={l} className={placement?.level === l ? "is-on" : undefined} aria-current={placement?.level === l ? "true" : undefined}>{levelLabel(l)}</li>
                ))}
              </ol>
              {placement ? (
                <>
                  <p className="level-from">{Math.round(placement.score_percent)}% in your placement test on {fmtDay(placement.finished_at)}.</p>
                  <h3>Topics to revise</h3>
                  {placement.weak_topics.length > 0
                    ? <ul className="topics">{placement.weak_topics.map((t) => <li key={t}>{t}</li>)}</ul>
                    : <p className="empty">No weak topics in your last test.</p>}
                </>
              ) : <p className="level-from">Take the placement test to find your level and the topics to revise.</p>}
            </section>
          </div>

          {cases.length > 0 && (
            <section className="block" aria-labelledby="results-h">
              <h2 id="results-h">Finished cases</h2>
              <ul className="rows" id="finished-cases">
                {(showAll ? cases : cases.slice(0, FEW)).map((c) => (
                  <li key={c.id} className="row">
                    <span className="row-pct">{Math.round(c.percent)}%</span>
                    <div className="row-main">
                      <p className="row-title">{levelLabel(c.level)} level, {modeLabel(c.mode)} mode</p>
                      <p className="row-sub">{c.score} of {c.max_score} points. Finished {fmtDate(c.finished_at)}.</p>
                      {c.outcome && <p className="row-outcome">{c.outcome}</p>}
                    </div>
                    <Link className="btn btn-line" to={`/case/${c.id}/review`}>Open review</Link>
                  </li>
                ))}
              </ul>
              {cases.length > FEW && (
                <button className="btn btn-quiet rows-more" aria-expanded={showAll} aria-controls="finished-cases" onClick={() => setShowAll(!showAll)}>
                  {showAll ? "Show fewer cases" : `Show all ${cases.length} cases`}
                </button>
              )}
            </section>
          )}

          {history.placements.length > 1 && (
            <section className="block" aria-labelledby="tests-h">
              <h2 id="tests-h">Placement tests</h2>
              <ul className="rows">
                {history.placements.map((p) => (
                  <li key={p.id} className="row">
                    <span className="row-pct">{Math.round(p.score_percent)}%</span>
                    <div className="row-main">
                      <p className="row-title">{levelLabel(p.level)} level</p>
                      <p className="row-sub">{fmtDate(p.finished_at)}</p>
                    </div>
                    <Link className="btn btn-line" to={`/case/new?placement=${p.id}`}>Start a case</Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
