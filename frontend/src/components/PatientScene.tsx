import { useEffect, useRef } from "react";
import type { PatientState } from "../lib/patientState";
import stableImg from "../assets/patient/stable.jpg";
import improvingImg from "../assets/patient/improving.jpg";
import worseImg from "../assets/patient/worse.jpg";
import criticalImg from "../assets/patient/critical.jpg";
import arrestImg from "../assets/patient/arrest.jpg";

/** One picture per condition, plus one with his eyes closed for when he is not breathing. */
type Look = PatientState | "arrest";
const IMAGES: Record<Look, string> = {
  stable: stableImg,
  improving: improvingImg,
  worse: worseImg,
  critical: criticalImg,
  arrest: arrestImg,
};
const LOOKS = Object.keys(IMAGES) as Look[];

const LABEL: Record<PatientState, string> = {
  improving: "Improving",
  stable: "Stable",
  worse: "Getting worse",
  critical: "Critical",
};

const BASE_RR = 20; // the CSS animation is one breath at this rate

type Props = { state: PatientState; breaths: number; paused: boolean; showLabel: boolean };

/**
 * The patient in bed, seen from above. On wide screens he fills the page behind the case;
 * on narrow screens he is a picture above the case.
 * His chest moves at the respiratory rate on the monitor. At 0 it stops and his eyes are closed.
 * In Exam mode the condition label is hidden; the picture still follows the vitals, like the monitor.
 */
export function PatientScene({ state, breaths, paused, showLabel }: Props) {
  const chest = useRef<HTMLDivElement>(null);
  const breathing = breaths > 0;
  const look: Look = breathing ? state : "arrest";

  // Change the speed without restarting the breath.
  useEffect(() => {
    if (breathing) chest.current?.getAnimations().forEach((a) => a.updatePlaybackRate(breaths / BASE_RR));
  }, [breaths, breathing]);

  const pictures = LOOKS.map((s) => (
    <img key={s} src={IMAGES[s]} alt="" aria-hidden="true" className={s === look ? "is-on" : undefined} />
  ));
  const alt = showLabel ? `The patient in bed, seen from above. Condition: ${LABEL[state]}.` : "The patient in bed, seen from above.";
  return (
    <figure className="patient-scene" data-state={state} data-look={look}>
      <div className="patient-frame" role="img" aria-label={alt}>
        <div className="patient-picture">
          {pictures}
          <div ref={chest} className={`patient-chest${breathing ? " is-breathing" : ""}${paused ? " is-paused" : ""}`}>{pictures}</div>
        </div>
      </div>
      {showLabel && (
        <figcaption className="patient-chip" aria-live="polite">
          Patient · {LABEL[state]}
        </figcaption>
      )}
    </figure>
  );
}
