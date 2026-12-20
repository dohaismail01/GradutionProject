import { PATIENT_STATES, type PatientState } from "../lib/patientState";
import stableImg from "../assets/patient/stable.jpg";
import improvingImg from "../assets/patient/improving.jpg";
import worseImg from "../assets/patient/worse.jpg";
import criticalImg from "../assets/patient/critical.jpg";

const IMAGES: Record<PatientState, string> = {
  stable: stableImg,
  improving: improvingImg,
  worse: worseImg,
  critical: criticalImg,
};

const LABEL: Record<PatientState, string> = {
  improving: "Improving",
  stable: "Stable",
  worse: "Getting worse",
  critical: "Critical",
};

/**
 * The patient in bed, seen from above. On wide screens it fills the page behind the case;
 * on narrow screens it is a picture above the case.
 * In Exam mode the condition label is hidden; the picture still follows the vitals, like the monitor.
 */
export function PatientScene({ state, showLabel }: { state: PatientState; showLabel: boolean }) {
  const alt = showLabel ? `The patient in bed, seen from above. Condition: ${LABEL[state]}.` : "The patient in bed, seen from above.";
  return (
    <figure className="patient-scene" data-state={state}>
      <div className="patient-frame" role="img" aria-label={alt}>
        {PATIENT_STATES.map((s) => (
          <img key={s} src={IMAGES[s]} alt="" aria-hidden="true" className={s === state ? "is-on" : undefined} />
        ))}
      </div>
      {showLabel && (
        <figcaption className="patient-chip" aria-live="polite">
          Patient · {LABEL[state]}
        </figcaption>
      )}
    </figure>
  );
}
