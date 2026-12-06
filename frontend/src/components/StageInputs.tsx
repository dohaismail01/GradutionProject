import { useState } from "react";
import type { Stage } from "../api";

type Props = {
  stage: Stage;
  busy: boolean;
  onSubmit: (selected: string[], justification: string | undefined) => void;
};

/** Pick one / select all / ranking / continue, plus the optional justification box. */
export function StageInputs({ stage, busy, onSubmit }: Props) {
  const options = stage.options ?? [];
  const [picked, setPicked] = useState<string[]>([]);
  const [order, setOrder] = useState<string[]>(() => options.map((o) => o.id));
  const [text, setText] = useState("");

  const kind = stage.kind;
  const max = stage.max_select ?? null;
  const min = stage.min_select;

  const selected = kind === "rank" ? order : kind === "info" ? [] : picked;
  const enough =
    kind === "single" ? picked.length === 1 : kind === "multi" ? picked.length >= min && (max === null || picked.length <= max) : true;

  function toggle(id: string) {
    if (kind === "single") return setPicked([id]);
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : max !== null && p.length >= max ? p : [...p, id]));
  }

  let helper = "";
  if (kind === "single") helper = "Choose one.";
  else if (kind === "multi") {
    helper = max === null ? `Select at least ${min}. Select all that apply.` : `Select ${min === max ? max : `${min} to ${max}`}.`;
  } else if (kind === "rank") helper = "Put the first thing you would do at the top. Drag, or use the arrows.";

  return (
    <form
      className="answer"
      onSubmit={(e) => {
        e.preventDefault();
        if (enough && !busy) onSubmit(selected, stage.justification_prompt ? text : undefined);
      }}
    >
      {(kind === "single" || kind === "multi") && (
        <fieldset className="choices">
          <legend className="sr-only">{stage.prompt}</legend>
          {helper && <p className="field-hint">{helper}{kind === "multi" && max !== null && picked.length >= max ? " You have reached the limit." : ""}</p>}
          {options.map((o) => {
            const on = picked.includes(o.id);
            const locked = kind === "multi" && max !== null && picked.length >= max && !on;
            return (
              <label key={o.id} className={`choice${on ? " is-on" : ""}${locked ? " is-locked" : ""}`}>
                <input
                  type={kind === "single" ? "radio" : "checkbox"}
                  name={stage.stage_id}
                  checked={on}
                  disabled={locked || busy}
                  onChange={() => toggle(o.id)}
                />
                <span>{o.label}</span>
              </label>
            );
          })}
        </fieldset>
      )}

      {kind === "rank" && <Ranking options={options} order={order} setOrder={setOrder} helper={helper} disabled={busy} />}

      {stage.justification_prompt && (
        <div className="justify">
          <label className="field-label" htmlFor="justification">{stage.justification_prompt}</label>
          <textarea
            id="justification"
            className="input textarea"
            rows={3}
            value={text}
            disabled={busy}
            onChange={(e) => setText(e.target.value)}
          />
          <p className="field-hint">Two or three lines is enough. It is scored for your reasoning and does not change what happens next.</p>
        </div>
      )}

      <div className="actions">
        <button className="btn btn-primary" type="submit" disabled={!enough || busy}>
          {busy ? "Sending" : kind === "info" ? "Continue" : "Submit answer"}
        </button>
        {!enough && kind !== "rank" && <span className="field-hint">{kind === "single" ? "Choose an option to continue." : `Select at least ${min}.`}</span>}
      </div>
    </form>
  );
}

function Ranking({
  options,
  order,
  setOrder,
  helper,
  disabled,
}: {
  options: { id: string; label: string }[];
  order: string[];
  setOrder: (o: string[]) => void;
  helper: string;
  disabled: boolean;
}) {
  const [drag, setDrag] = useState<string | null>(null);
  const label = (id: string) => options.find((o) => o.id === id)?.label ?? id;

  function move(from: number, to: number) {
    if (to < 0 || to >= order.length || from === to) return;
    const next = order.slice();
    const [item] = next.splice(from, 1);
    next.splice(to, 0, item);
    setOrder(next);
  }

  return (
    <div className="ranking">
      <p className="field-hint">{helper}</p>
      <ol className="rank-list">
        {order.map((id, i) => (
          <li
            key={id}
            className={`rank-item${drag === id ? " is-dragging" : ""}`}
            draggable={!disabled}
            onDragStart={() => setDrag(id)}
            onDragEnd={() => setDrag(null)}
            onDragOver={(e) => e.preventDefault()}
            onDrop={() => {
              if (drag) move(order.indexOf(drag), i);
              setDrag(null);
            }}
          >
            <span className="rank-no" aria-hidden="true">{i + 1}</span>
            <span className="rank-label">{label(id)}</span>
            <span className="rank-btns">
              <button type="button" className="btn btn-icon" disabled={disabled || i === 0} onClick={() => move(i, i - 1)} aria-label={`Move "${label(id)}" up`}>
                <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 2 L11 9 L1 9 Z" /></svg>
              </button>
              <button type="button" className="btn btn-icon" disabled={disabled || i === order.length - 1} onClick={() => move(i, i + 1)} aria-label={`Move "${label(id)}" down`}>
                <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M6 10 L11 3 L1 3 Z" /></svg>
              </button>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}
