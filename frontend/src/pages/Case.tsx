import { useCallback, useEffect, useRef, useState } from "react";
import { useBlocker, useLocation, useNavigate, useParams } from "react-router-dom";
import { isTeachingMove, type CaseStage, type OrderResult, type SubmitResult, type Vitals } from "../api";
import { ErrorNote, GradeBadge, gradeClass, Loading } from "../components/Bits";
import { MoveReview } from "../components/MoveReview";
import { PatientFileDialog } from "../components/PatientFileDialog";
import { PatientScene } from "../components/PatientScene";
import { patientStateFromVitals, worseOf } from "../lib/patientState";
import { ScoreBar } from "../components/ScoreBar";
import { StageInputs } from "../components/StageInputs";
import { TestSearch } from "../components/TestSearch";
import { VitalsMonitor } from "../components/VitalsMonitor";
import { call, errorMessage, isStatus } from "../lib/call";
import { levelLabel, modeLabel, signed } from "../lib/format";

type Header = {
  clock: string;
  minutes_since_arrival: number;
  vitals: Vitals;
  score: number | null;
  max_so_far: number | null;
};
const header = (r: Header): Header => ({
  clock: r.clock,
  minutes_since_arrival: r.minutes_since_arrival,
  vitals: r.vitals,
  score: r.score,
  max_so_far: r.max_so_far,
});

type OrderEntry = { key: number; label: string; clock: string; result: string; grading: OrderResult["grading"] };

const pendingKey = (id: string) => `case-pending-${id}`;
function savePending(id: string, r: SubmitResult | null) {
  try {
    if (r) sessionStorage.setItem(pendingKey(id), JSON.stringify(r));
    else sessionStorage.removeItem(pendingKey(id));
  } catch {
    /* storage can be blocked; the screen still works */
  }
}
function loadPending(id: string): SubmitResult | null {
  try {
    const raw = sessionStorage.getItem(pendingKey(id));
    return raw ? (JSON.parse(raw) as SubmitResult) : null;
  } catch {
    return null;
  }
}

export default function Case() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const loc = useLocation();
  const initial = (loc.state as { initial?: CaseStage } | null)?.initial;

  const [snap, setSnap] = useState<CaseStage | null>(initial && initial.session_id === id ? initial : null);
  const [pending, setPending] = useState<SubmitResult | null>(null);
  const [log, setLog] = useState<OrderEntry[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [paused, setPaused] = useState(false); // stops the heartbeat line and the breathing
  const [fileOpen, setFileOpen] = useState(false);
  const stageHeading = useRef<HTMLHeadingElement>(null);
  const logKey = useRef(0);

  // No Back button: the browser's back and forward buttons are blocked while a case is open.
  const blocker = useBlocker(({ historyAction }) => historyAction === "POP");
  useEffect(() => {
    if (blocker.state === "blocked") blocker.reset();
  }, [blocker]);

  const load = useCallback(async () => {
    setLoadErr(null);
    try {
      const c = await call<CaseStage>(`/case/${id}`);
      if (c.complete) {
        savePending(id, null);
        nav(`/case/${id}/review`, { replace: true });
        return;
      }
      // After a reload, bring back the feedback the student had not read yet.
      const saved = loadPending(id);
      if (saved && !saved.complete && saved.stage && saved.stage.stage_id === c.stage?.stage_id) {
        setPending(saved);
        setSnap({ ...c, ...header(saved) });
      } else {
        if (saved) savePending(id, null);
        setSnap(c);
      }
    } catch (e) {
      setLoadErr(isStatus(e, 404) ? "This case was not found. It may belong to another account." : errorMessage(e));
    }
  }, [id, nav]);

  useEffect(() => {
    void load();
  }, [load]);

  const stageId = snap?.stage?.stage_id;
  useEffect(() => {
    stageHeading.current?.focus();
    window.scrollTo({ top: 0 });
  }, [stageId, pending]);

  async function onOrder(hit: { id: string; label: string }) {
    const r = await call<OrderResult>(`/case/${id}/order`, { body: { option_id: hit.id } });
    setSnap((s) =>
      s && { ...s, ...header(r), stage: s.stage ? { ...s.stage, budget_left: r.budget_left } : s.stage },
    );
    setLog((l) => [...l, { key: ++logKey.current, label: r.grading?.label ?? hit.label, clock: r.clock, result: r.result, grading: r.grading ?? null }]);
  }

  async function onSubmit(selected: string[], justification: string | undefined) {
    setBusy(true);
    setErr(null);
    try {
      const body: { selected: string[]; justification?: string } = { selected };
      if (justification !== undefined) body.justification = justification.trim();
      const r = await call<SubmitResult>(`/case/${id}/submit`, { body });
      setSnap((s) => s && { ...s, ...header(r) });
      if (r.move) {
        setPending(r);
        savePending(id, r);
      } else {
        advance(r);
      }
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function advance(r: SubmitResult) {
    savePending(id, null);
    setPending(null);
    if (r.complete) {
      nav(`/case/${id}/review`, { replace: true });
      return;
    }
    setLog([]);
    setSnap((s) => s && { ...s, stage: r.stage ?? null });
  }

  if (loadErr) return <ErrorNote onRetry={() => void load()}>{loadErr}</ErrorNote>;
  if (!snap) return <Loading label="Opening your case" />;

  const stage = snap.stage;
  const teaching = snap.mode === "teaching";
  const ordered = stage?.budget_total != null && stage.budget_left != null ? stage.budget_total - stage.budget_left : log.length;

  // The patient picture follows the vitals. In Teaching mode a harmful choice also shows him getting worse.
  let patient = patientStateFromVitals(snap.vitals, snap.minutes_since_arrival);
  const move = pending?.move;
  if (teaching && move && isTeachingMove(move) && move.items.some((i) => i.grade === "Harmful")) {
    patient = worseOf(patient, "worse");
  }

  return (
    <div className="case has-scene">
      <VitalsMonitor clock={snap.clock} minutes={snap.minutes_since_arrival} vitals={snap.vitals} paused={paused} onPause={() => setPaused(!paused)} />

      <div className="case-bar">
        <div className="case-tags">
          <span className="tag tag-mode">{modeLabel(snap.mode)} mode</span>
          <span className="tag">{levelLabel(snap.level)} level</span>
        </div>
        <ScoreBar mode={snap.mode} score={snap.score} max={snap.max_so_far} />
        <button className="btn btn-line" onClick={() => setFileOpen(true)}>Patient file</button>
      </div>

      <PatientScene state={patient} breaths={snap.vitals.rr} paused={paused} showLabel={teaching} />

      <article className="chart">
        {pending && pending.move ? (
          <MoveReview move={pending.move} last={pending.complete} onContinue={() => advance(pending)} />
        ) : stage ? (
          <>
            <p className="chart-phase">{stage.phase}</p>
            <h1 className="h-stage" tabIndex={-1} ref={stageHeading}>{stage.title}</h1>
            <p className="narrative">{stage.narrative}</p>
            {teaching && stage.hint && (
              <details className="hint">
                <summary>Need a hint?</summary>
                <p>{stage.hint}</p>
              </details>
            )}

            <h2 className="task">{stage.prompt}</h2>

            {stage.kind === "orders" ? (
              <div className="orders">
                {stage.budget_left != null && stage.budget_total != null && (
                  <p className="budget" role="status">
                    <span className="budget-pips" aria-hidden="true">
                      {Array.from({ length: stage.budget_total }, (_, i) => <i key={i} className={i < ordered ? "is-used" : undefined} />)}
                    </span>
                    {stage.budget_left} of {stage.budget_total} orders left
                  </p>
                )}
                <TestSearch caseId={id} disabled={busy || stage.budget_left === 0} onOrder={onOrder} />

                {log.length > 0 && (
                  <ol className="order-log" aria-label="Orders and results">
                    {log.toReversed().map((e) => (
                      <li key={e.key} className={`order${e.grading ? ` ${gradeClass(e.grading.grade)}-edge` : ""}`}>
                        <p className="order-head">
                          <span className="order-time">{e.clock}</span>
                          <strong>{e.label}</strong>
                          {e.grading && <><GradeBadge grade={e.grading.grade} /><span className="item-points">{signed(e.grading.points)}</span></>}
                        </p>
                        <p className="order-result">{e.result}</p>
                        {e.grading && <p className="order-why">{e.grading.feedback}</p>}
                        {e.grading?.ideal_better && <p className="item-better"><strong>Why the ideal choice is better.</strong> {e.grading.ideal_better}</p>}
                      </li>
                    ))}
                  </ol>
                )}

                {err && <ErrorNote>{err}</ErrorNote>}
                <div className="actions">
                  <button className="btn btn-primary" disabled={busy || ordered === 0} onClick={() => void onSubmit([], undefined)}>
                    {busy ? "Sending" : stage.budget_left === 0 ? "Finish ordering (no orders left)" : "Finish ordering"}
                  </button>
                  {ordered === 0 && <span className="field-hint">Order at least one test to continue.</span>}
                </div>
              </div>
            ) : (
              <>
                {err && <ErrorNote>{err}</ErrorNote>}
                <StageInputs key={stage.stage_id} stage={stage} busy={busy} onSubmit={(s, j) => void onSubmit(s, j)} />
              </>
            )}
          </>
        ) : (
          <ErrorNote onRetry={() => void load()}>This case has no current step. Reload to continue.</ErrorNote>
        )}
      </article>

      <PatientFileDialog caseId={id} open={fileOpen} refreshKey={snap.minutes_since_arrival} onClose={() => setFileOpen(false)} />
    </div>
  );
}
