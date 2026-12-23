import { useEffect, useId, useRef, useState } from "react";
import { call, errorMessage } from "../lib/call";

type Hit = { id: string; label: string };

type Props = {
  caseId: string;
  disabled: boolean;
  /** Called with the chosen test. Resolves when the order is done. */
  onOrder: (hit: Hit) => Promise<void>;
};

/** There is no list of tests on purpose: the student has to know what to look for. */
export function TestSearch({ caseId, disabled, onOrder }: Props) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [active, setActive] = useState(-1);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const seq = useRef(0);
  const listId = useId();

  useEffect(() => {
    const term = q.trim();
    const mine = ++seq.current;
    if (term.length < 2) {
      setHits([]);
      setSearched(false);
      setActive(-1);
      return;
    }
    const t = window.setTimeout(async () => {
      try {
        const res = await call<Hit[]>(`/case/${caseId}/search?q=${encodeURIComponent(term)}`);
        if (mine !== seq.current) return; // a newer search is running
        setHits(res);
        setSearched(true);
        setActive(res.length ? 0 : -1);
        setErr(null);
      } catch (e) {
        if (mine === seq.current) setErr(errorMessage(e));
      }
    }, 250);
    return () => window.clearTimeout(t);
  }, [q, caseId]);

  async function order(hit: Hit) {
    if (busy || disabled) return;
    setBusy(true);
    setErr(null);
    try {
      await onOrder(hit);
      setQ("");
      setHits([]);
      setSearched(false);
    } catch (e) {
      setErr(errorMessage(e));
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown" && hits.length) {
      e.preventDefault();
      setActive((a) => (a + 1) % hits.length);
    } else if (e.key === "ArrowUp" && hits.length) {
      e.preventDefault();
      setActive((a) => (a - 1 + hits.length) % hits.length);
    } else if (e.key === "Enter" && active >= 0 && hits[active]) {
      e.preventDefault();
      void order(hits[active]);
    } else if (e.key === "Escape") {
      setQ("");
    }
  }

  const open = hits.length > 0;
  return (
    <div className="search">
      <label className="field-label" htmlFor={`${listId}-in`}>Search for a test or question</label>
      <input
        id={`${listId}-in`}
        ref={input}
        className="input"
        type="search"
        autoComplete="off"
        placeholder="For example: ECG, troponin, blood pressure in both arms"
        value={q}
        disabled={disabled}
        readOnly={busy} // not disabled: a disabled box loses the cursor
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={onKey}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
      />
      <p className="field-hint">Type at least 2 letters. Each order costs time, and one order is placed at a time.</p>
      {err && <p className="field-error" role="alert">{err}</p>}
      <ul id={listId} className="hits" role="listbox" hidden={!open}>
        {hits.map((h, i) => (
          <li
            key={h.id}
            id={`${listId}-${i}`}
            role="option"
            aria-selected={i === active}
            className={`hit${i === active ? " is-active" : ""}`}
            onMouseEnter={() => setActive(i)}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => void order(h)}
          >
            <span>{h.label}</span>
            <span className="hit-action">Order</span>
          </li>
        ))}
      </ul>
      {searched && !open && q.trim().length >= 2 && (
        <p className="field-hint" role="status">Nothing matches "{q.trim()}". Try another word, or you may have ordered it already.</p>
      )}
    </div>
  );
}
