import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import type { CaseStage, MyHistory } from "../api";
import { Chip, ErrorNote, Loading } from "../components/Bits";
import { call, errorMessage } from "../lib/call";
import { fmtDate, levelLabel, type Level, type Mode } from "../lib/format";

const LEVELS: { id: Level; note: string }[] = [
  { id: "easy", note: "A hospital with a cath lab on site." },
  { id: "medium", note: "A district hospital, with the nearest cath lab hours away." },
  { id: "hard", note: "The most demanding presentation." },
];

export default function ModeChoice() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const wanted = params.get("placement");
  const [history, setHistory] = useState<MyHistory | null>(null);
  const [mode, setMode] = useState<Mode | null>(null);
  const [override, setOverride] = useState<Level | null>(null);
  const [chooseLevel, setChooseLevel] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    call<MyHistory>("/me/history").then(setHistory).catch((e) => setErr(errorMessage(e)));
  }, []);

  if (!history) return err ? <ErrorNote>{err}</ErrorNote> : <Loading label="Loading your placement result" />;

  const placement = wanted ? history.placements.find((p) => p.id === wanted) : history.placements[0];
  const needsLevel = !placement; // nothing to take the level from
  const showPicker = chooseLevel || needsLevel;
  const level = showPicker ? override : (placement?.level ?? null);
  const ready = mode !== null && (placement ? !showPicker || override !== null : override !== null);

  async function start() {
    if (!mode) return;
    setBusy(true);
    setErr(null);
    try {
      const body: { mode: Mode; placement_id?: string; level?: Level } = { mode };
      if (placement) body.placement_id = placement.id;
      if (showPicker && override) body.level = override;
      const c = await call<CaseStage>("/case/start", { body });
      nav(`/case/${c.session_id}`, { replace: true, state: { initial: c } });
    } catch (e) {
      setErr(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <div className="choose">
      <header className="page-head">
        <h1>Set up your case</h1>
        {placement && !showPicker ? (
          <p className="lede">
            Your level is <strong>{levelLabel(placement.level)}</strong>, from your placement test on {fmtDate(placement.finished_at)}.
          </p>
        ) : (
          <p className="lede">Choose the level to start at. A placement test would choose it for you.</p>
        )}
        {placement && !showPicker && placement.weak_topics.length > 0 && (
          <p className="row-chips"><span className="cites-label">Topics to revise</span>{placement.weak_topics.map((t) => <Chip key={t}>{t}</Chip>)}</p>
        )}
      </header>

      {showPicker && (
        <fieldset className="mode-set">
          <legend className="h-legend">Level</legend>
          <div className="mode-grid three">
            {LEVELS.map((l) => (
              <label key={l.id} className={`mode${override === l.id ? " is-on" : ""}`}>
                <input type="radio" name="level" checked={override === l.id} onChange={() => setOverride(l.id)} />
                <span className="mode-name">{levelLabel(l.id)}</span>
                <span className="mode-note">{l.note}</span>
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {placement && (
        <p className="level-switch">
          <button type="button" className="btn btn-quiet" onClick={() => { setChooseLevel(!chooseLevel); setOverride(null); }}>
            {chooseLevel ? `Use my ${levelLabel(placement.level)} level` : "Choose a different level"}
          </button>
        </p>
      )}

      <fieldset className="mode-set">
        <legend className="h-legend">Mode</legend>
        <div className="mode-grid">
          <label className={`mode${mode === "teaching" ? " is-on" : ""}`}>
            <input type="radio" name="mode" checked={mode === "teaching"} onChange={() => setMode("teaching")} />
            <span className="mode-name">Teaching</span>
            <span className="mode-note">After every move you see the grade, the points and why, with the lecture page to read.</span>
          </label>
          <label className={`mode${mode === "exam" ? " is-on" : ""}`}>
            <input type="radio" name="mode" checked={mode === "exam"} onChange={() => setMode("exam")} />
            <span className="mode-name">Exam</span>
            <span className="mode-note">Nothing is graded until the end. Then you see each move next to the ideal path.</span>
          </label>
        </div>
      </fieldset>

      {err && <ErrorNote>{err}</ErrorNote>}
      <div className="actions">
        <button className="btn btn-primary" disabled={!ready || busy} onClick={() => void start()}>
          {busy ? "Starting the case" : level ? `Start the ${levelLabel(level)} case` : "Start the case"}
        </button>
        <span className="field-hint">You can stop at any point. Your case is saved, and you cannot go back to change a finished move.</span>
      </div>
    </div>
  );
}
