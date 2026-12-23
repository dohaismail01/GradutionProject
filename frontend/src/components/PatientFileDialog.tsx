import { useEffect, useRef, useState } from "react";
import type { PatientFile } from "../api";
import { call, errorMessage } from "../lib/call";
import { ErrorNote, Loading } from "./Bits";

type Props = { caseId: string; open: boolean; refreshKey: number; onClose: () => void };

/** Read-only file of everything seen and done. It never shows grades. */
export function PatientFileDialog({ caseId, open, refreshKey, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const [file, setFile] = useState<PatientFile | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let live = true;
    call<PatientFile>(`/case/${caseId}/patient-file`)
      .then((f) => live && (setFile(f), setErr(null)))
      .catch((e) => live && setErr(errorMessage(e)));
    return () => {
      live = false;
    };
  }, [open, caseId, refreshKey]);

  return (
    <dialog ref={ref} className="drawer" onClose={onClose} onClick={(e) => e.target === ref.current && onClose()} aria-labelledby="pf-title">
      <div className="drawer-inner">
        <div className="drawer-head">
          <h2 id="pf-title">Patient file</h2>
          <button className="btn btn-line" onClick={onClose}>Close</button>
        </div>
        <p className="field-hint">Everything you have seen and done so far. Nothing here is graded.</p>
        {err && <ErrorNote>{err}</ErrorNote>}
        {!file && !err && <Loading label="Opening the file" />}
        {file && (
          <>
            <h3 className="drawer-sub">Now: {file.clock}</h3>
            <dl className="pf-vitals">
              {[
                ["Heart rate", file.vitals.hr, "bpm"],
                ["Blood pressure", file.vitals.bp, "mmHg"],
                ["SpO₂", file.vitals.spo2, "%"],
                ["Resp. rate", file.vitals.rr, "/min"],
                ["Temp", file.vitals.temp.toFixed(1), "°C"],
                ["Rhythm", file.vitals.rhythm, ""],
              ].map(([name, value, unit]) => <div key={name}><dt>{name}</dt><dd>{value} <span>{unit}</span></dd></div>)}
            </dl>

            <h3 className="drawer-sub">Results</h3>
            {file.results.length === 0 ? (
              <p className="field-hint">No tests ordered yet.</p>
            ) : (
              <ul className="pf-list">
                {file.results.map((r, i) => (
                  <li key={`${r.test}-${i}`} className="pf-result">
                    <div className="pf-line">
                      <strong>{r.test}</strong>
                      <span className={`pf-status ${r.status === "pending" ? "is-pending" : "is-done"}`}>{r.status === "pending" ? "Pending" : "Resulted"}</span>
                    </div>
                    <p>{r.result}</p>
                    <p className="field-hint">Ordered at +{r.ordered_at_min} min</p>
                  </li>
                ))}
              </ul>
            )}

            <h3 className="drawer-sub">Actions taken</h3>
            {file.actions.length === 0 ? (
              <p className="field-hint">Nothing yet.</p>
            ) : (
              <ul className="pf-list pf-actions">
                {file.actions.map((a, i) => {
                  const [, time, text] = /^\[(\+\d+ min)\] (.*)$/s.exec(a) ?? [null, "", a];
                  return <li key={i}>{time && <span className="pf-time">{time}</span>}<span>{text}</span></li>;
                })}
              </ul>
            )}
          </>
        )}
      </div>
    </dialog>
  );
}
