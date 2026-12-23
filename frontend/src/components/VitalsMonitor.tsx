import { useState } from "react";
import type { Vitals } from "../api";
import { HeartTrace } from "./HeartTrace";

type Trend = "up" | "down" | "steady";

function TrendMark({ t }: { t?: Trend }) {
  if (!t || t === "steady") return null;
  return (
    <svg className={`trend trend-${t}`} viewBox="0 0 10 10" role="img" aria-label={t === "up" ? "rising" : "falling"}>
      <title>{t === "up" ? "rising" : "falling"}</title>
      <path d={t === "up" ? "M5 1 L9 8 L1 8 Z" : "M5 9 L9 2 L1 2 Z"} />
    </svg>
  );
}

/** True when the monitor should alarm: not sinus rhythm, no pulse, or low oxygen. */
export function isAlarm(v: Vitals) {
  return !/^sinus/i.test(v.rhythm) || v.hr === 0 || v.spo2 < 90;
}

type Channel = { key: string; label: string; value: string; unit: string; cls: string; trend?: Trend };

type Props = { clock: string; minutes: number; vitals: Vitals; paused: boolean; onPause: () => void };

export function VitalsMonitor({ clock, minutes, vitals, paused, onPause }: Props) {
  // Remember which channels changed since the last update, so each one can flash once.
  const [seen, setSeen] = useState(vitals);
  const [changedKeys, setChangedKeys] = useState<string[]>([]);
  if (seen !== vitals) {
    const keys = ["hr", "bp", "spo2", "rr", "temp", "rhythm"] as const;
    setChangedKeys(keys.filter((k) => seen[k] !== vitals[k]));
    setSeen(vitals);
  }

  const tr = vitals.trend as Record<string, Trend | undefined>;
  const channels: Channel[] = [
    { key: "hr", label: "Heart rate", value: String(vitals.hr), unit: "bpm", cls: "ch-hr", trend: tr.hr },
    { key: "bp", label: "Blood pressure", value: vitals.bp, unit: "mmHg", cls: "ch-bp", trend: tr.sys },
    { key: "spo2", label: "SpO₂", value: String(vitals.spo2), unit: "%", cls: "ch-spo2", trend: tr.spo2 },
    { key: "rr", label: "Resp. rate", value: String(vitals.rr), unit: "/min", cls: "ch-rr", trend: tr.rr },
    { key: "temp", label: "Temp", value: vitals.temp.toFixed(1), unit: "°C", cls: "ch-temp" },
  ];
  const changed = (k: string) => changedKeys.includes(k);
  const alarm = isAlarm(vitals);

  return (
    <section className="monitor" data-alarm={alarm} aria-label="Patient monitor">
      <div className="monitor-clock">
        <span className="monitor-time">{clock}</span>
        <span className="monitor-since">{minutes === 0 ? "Arrival" : `+${minutes} min since arrival`}</span>
      </div>
      <dl className="channels">
        {channels.map((c) => (
          <div key={c.key} className={`channel ${c.cls}`}>
            <dt>{c.label}</dt>
            <dd>
              <span key={c.value} className={`channel-val${changed(c.key) ? " is-changed" : ""}`}>{c.value}</span>
              <span className="channel-unit">{c.unit}</span>
              {c.trend && <TrendMark t={c.trend} />}
            </dd>
          </div>
        ))}
      </dl>
      <div className="monitor-rhythm">
        <p>
          <span className="sr-only">Rhythm: </span>
          <span key={vitals.rhythm} className={`rhythm-name${changed("rhythm") ? " is-changed" : ""}`}>{vitals.rhythm}</span>
        </p>
        <div className="trace">
          <HeartTrace vitals={vitals} paused={paused} />
          <button type="button" className="trace-toggle" aria-label={paused ? "Play movement" : "Pause movement"} title={paused ? "Play movement" : "Pause movement"} onClick={onPause}>
            <svg viewBox="0 0 12 12" aria-hidden="true"><path d={paused ? "M3 1.5L10.5 6L3 10.5Z" : "M2.5 1.5H5V10.5H2.5ZM7 1.5H9.5V10.5H7Z"} /></svg>
          </button>
        </div>
      </div>
      <p className="sr-only" role="status" aria-live="polite">
        {`Clock ${clock}. Heart rate ${vitals.hr}. Blood pressure ${vitals.bp}. Oxygen saturation ${vitals.spo2} percent. Respiratory rate ${vitals.rr}. Rhythm ${vitals.rhythm}.${alarm ? " Alarm." : ""}`}
      </p>
    </section>
  );
}
