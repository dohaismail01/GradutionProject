import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { CaseStage, MyHistory, MySessions } from "../api";
import { useAuth } from "../auth/AuthContext";
import { Chip, ErrorNote, Loading } from "../components/Bits";
import { call, errorMessage } from "../lib/call";
import { fmtDate, levelLabel, modeLabel } from "../lib/format";

export default function Home() {
  const { user } = useAuth();
  const nav = useNavigate();
  const [sessions, setSessions] = useState<MySessions | null>(null);
  const [history, setHistory] = useState<MyHistory | null>(null);
  const [err, setErr] = useState<string | null>(null);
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
  const lastPlacement = history?.placements[0];

  return (
    <div className="home">
      <header className="page-head">
        <h1>Hello, {user?.name.split(" ")[0]}.</h1>
        <p className="lede">Start a new case, pick up where you stopped, or look back at your results.</p>
      </header>

      {err && <ErrorNote onRetry={load}>{err}</ErrorNote>}
      {!sessions && !err && <Loading label="Loading your sessions" />}

      {sessions && history && (
        <>
          {unfinished.length > 0 && (
            <section className="block" aria-labelledby="continue-h">
              <h2 id="continue-h">Continue</h2>
              <ul className="rows">
                {unfinished.map((s) => (
                  <li key={s.id} className="row">
                    <div className="row-main">
                      <p className="row-title">{s.progress}</p>
                      <p className="row-sub">{modeLabel(s.mode)} mode, {levelLabel(s.level)} level. Started {fmtDate(s.started_at)}.</p>
                    </div>
                    <button className="btn btn-primary" disabled={busyId === s.id} onClick={() => void resume(s.id)}>
                      {busyId === s.id ? "Opening" : "Continue case"}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="block" aria-labelledby="new-h">
            <h2 id="new-h">Start something new</h2>
            <div className="starts">
              <div className="start">
                <h3>Placement test</h3>
                <p>Ten questions from the lectures. The result sets your level, and shows the topics to revise.</p>
                <Link className="btn btn-primary" to="/placement">Take the placement test</Link>
              </div>
              <div className="start">
                <h3>A new case</h3>
                <p>
                  {lastPlacement
                    ? `Starts at your ${levelLabel(lastPlacement.level)} level from your last placement test. You can choose a different level.`
                    : "Take the placement test first, or choose a level yourself."}
                </p>
                <Link className="btn btn-line" to="/case/new">Start a case</Link>
              </div>
            </div>
          </section>

          <section className="block" aria-labelledby="results-h">
            <h2 id="results-h">Your results</h2>
            {history.cases.length === 0 && history.placements.length === 0 ? (
              <p className="empty">Nothing here yet. Finished placement tests and cases will appear here.</p>
            ) : (
              <>
                {history.cases.length > 0 && (
                  <>
                    <h3 className="sub">Cases</h3>
                    <ul className="rows">
                      {history.cases.map((c) => (
                        <li key={c.id} className="row">
                          <div className="row-main">
                            <p className="row-title">
                              {c.score} of {c.max_score} points <span className="pct">({Math.round(c.percent)}%)</span>
                            </p>
                            <p className="row-sub">{modeLabel(c.mode)} mode, {levelLabel(c.level)} level. Finished {fmtDate(c.finished_at)}.</p>
                            {c.outcome && <p className="row-outcome">{c.outcome}</p>}
                          </div>
                          <Link className="btn btn-line" to={`/case/${c.id}/review`}>Open review</Link>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                {history.placements.length > 0 && (
                  <>
                    <h3 className="sub">Placement tests</h3>
                    <ul className="rows">
                      {history.placements.map((p) => (
                        <li key={p.id} className="row">
                          <div className="row-main">
                            <p className="row-title">{levelLabel(p.level)} level <span className="pct">({Math.round(p.score_percent)}%)</span></p>
                            <p className="row-sub">{fmtDate(p.finished_at)}</p>
                            {p.weak_topics.length > 0 && (
                              <p className="row-chips"><span className="cites-label">Revise</span>{p.weak_topics.map((t) => <Chip key={t}>{t}</Chip>)}</p>
                            )}
                          </div>
                          <Link className="btn btn-line" to={`/case/new?placement=${p.id}`}>Start a case</Link>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </>
            )}
          </section>
        </>
      )}
    </div>
  );
}
