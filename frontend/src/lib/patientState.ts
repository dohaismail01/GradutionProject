import type { Vitals } from "../api";
import { isAlarm } from "../components/VitalsMonitor";

export type PatientState = "improving" | "stable" | "worse" | "critical";

export const PATIENT_STATES: PatientState[] = ["improving", "stable", "worse", "critical"];

/**
 * How the patient looks, read from the vitals the case already sends.
 * The picture never shows anything the monitor does not already show.
 */
export function patientStateFromVitals(v: Vitals, minutes: number): PatientState {
  const sys = Number.parseInt(v.bp, 10) || 0;
  if (isAlarm(v) || sys < 80 || v.hr >= 125) return "critical";
  if (sys < 100 || v.hr >= 105 || v.rr >= 24 || v.spo2 < 94) return "worse";
  if (minutes > 0 && v.hr <= 88 && sys >= 110 && sys <= 135 && v.spo2 >= 95 && v.rr <= 20) return "improving";
  return "stable";
}

/** The worse of two states (used in Teaching mode when a choice was harmful). */
export function worseOf(a: PatientState, b: PatientState): PatientState {
  return PATIENT_STATES.indexOf(a) >= PATIENT_STATES.indexOf(b) ? a : b;
}
