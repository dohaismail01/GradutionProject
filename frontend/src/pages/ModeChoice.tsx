import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { CaseStage, MyHistory } from "../api";
import { ErrorNote, Loading } from "../components/Bits";
import { LevelArt, ModeArt } from "../components/SetupArt";
import { call, errorMessage } from "../lib/call";
import { fmtDay, levelLabel, modeLabel, type Level, type Mode } from "../lib/format";

const LEVELS: { id: Level; note: string }[] = [
  { id: "easy", note: "A hospital with a cath lab on site." },
  { id: "medium", note: "A district hospital, with the nearest cath lab hours away." },
  { id: "hard", note: "The most demanding presentation." },
];

const MODES: { id: Mode; note: string }[] = [
  { id: "teaching", note: "After every move you see the grade, the points and why, with the lecture page to read." },
  { id: "exam", note: "Nothing is graded until the end. Then you see each move next to the ideal path." },
];

export default function ModeChoice() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const wanted = params.get("placement");
  const [history, setHistory] = useState<MyHistory | null>(null);
  const [mode, setMode] = useState<Mode | null>(null);
  const [picked, setPicked] = useState<Level | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    call<MyHistory>("/me/history").then(setHistory).catch((e) => setErr(errorMessage(e)));
  }, []);

  if (!history) return err ? <ErrorNote>{err}</ErrorNote> : <Loading label="Loading your placement result" />;

  const placement = wanted ? history.placements.find((p) => p.id === wanted) : history.placements[0];
  const level = picked ?? placement?.level ?? null; // the placement level is chosen until the student picks another
  const ready = mode !== null && level !== null;

  async function start() {
    if (!mode || !level) return;
    setBusy(true);
    setErr(null);
    try {
      const body: { mode: Mode; placement_id?: string; level?: Level } = { mode };
      if (placement) body.placement_id = placement.id;
      if (level !== placement?.level) body.level = level;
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
        {placement ? (
          <p className="lede">
            Your placement test on {fmtDay(placement.finished_at)} put you at the <strong>{levelLabel(placement.level)}</strong> level. You can choose a different one.
          </p>
        ) : (
          <p className="lede">
            Not sure which level to choose? <Link to="/placement">Take the placement test</Link> to find yours.
          </p>
        )}
      </header>

      <fieldset className="pick-set">
        <legend>Level</legend>
        <div className="picks picks-level">
          {LEVELS.map((l) => (
            <label key={l.id} className="pick">
              <input type="radio" name="level" checked={level === l.id} onChange={() => setPicked(l.id)} />
              <LevelArt level={l.id} />
              <span className="pick-text">
                <span className="pick-name">{levelLabel(l.id)}{placement?.level === l.id && <span className="pick-mine">Your level</span>}</span>
                <span className="pick-note">{l.note}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {placement && placement.weak_topics.length > 0 && (
        <p className="setup-topics"><strong>Topics to revise:</strong> {placement.weak_topics.join(", ")}</p>
      )}

      <fieldset className="pick-set">
        <legend>Mode</legend>
        <div className="picks picks-mode">
          {MODES.map((m) => (
            <label key={m.id} className="pick">
              <input type="radio" name="mode" checked={mode === m.id} onChange={() => setMode(m.id)} />
              <ModeArt mode={m.id} />
              <span className="pick-text">
                <span className="pick-name">{modeLabel(m.id)}</span>
                <span className="pick-note">{m.note}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <p className="field-hint">Your case is saved, so you can stop at any point. You cannot go back and change a finished move.</p>
      <div className="setup-start">
        {err && <ErrorNote>{err}</ErrorNote>}
        <p className="setup-choice" role="status">
          {ready ? `${levelLabel(level)} level, ${modeLabel(mode)} mode` : level ? "Choose a mode to start." : mode ? "Choose a level to start." : "Choose a level and a mode to start."}
        </p>
        <button className="btn btn-primary" disabled={!ready || busy} onClick={() => void start()}>{busy ? "Starting the case" : "Start the case"}</button>
      </div>
    </div>
  );
}
