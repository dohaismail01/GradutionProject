import { useState } from "react";
import type { Vitals } from "../api";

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

export function VitalsMonitor({ clock, minutes, vitals }: { clock: string; minutes: number; vitals: Vitals }) {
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
        <div className="channel ch-rhythm">
          <dt>Rhythm</dt>
          <dd>
            <span key={vitals.rhythm} className={`channel-val channel-text${changed("rhythm") ? " is-changed" : ""}`}>
              {vitals.rhythm}
            </span>
          </dd>
        </div>
      </dl>
      <p className="sr-only" role="status" aria-live="polite">
        {`Clock ${clock}. Heart rate ${vitals.hr}. Blood pressure ${vitals.bp}. Oxygen saturation ${vitals.spo2} percent. Respiratory rate ${vitals.rr}. Rhythm ${vitals.rhythm}.${alarm ? " Alarm." : ""}`}
      </p>
    </section>
  );
}
