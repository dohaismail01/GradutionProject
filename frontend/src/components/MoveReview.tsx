import type { ExamMove, MoveItem, TeachingMove } from "../api";
import { isTeachingMove } from "../api";
import { signed } from "../lib/format";
import { Chip, GradeBadge, gradeClass } from "./Bits";

export function ItemRow({ item }: { item: MoveItem }) {
  if (item.missed) {
    return (
      <li className="item item-missed">
        <div className="item-head">
          <span className="grade g-missed">Missed</span>
          <span className="item-label">{item.label}</span>
          <span className="item-points">{signed(item.points)}</span>
        </div>
        {item.feedback && <p className="item-feedback">{item.feedback}</p>}
        <Citations list={item.citations} />
      </li>
    );
  }
  return (
    <li className={`item ${gradeClass(item.grade)}-edge`}>
      <div className="item-head">
        <GradeBadge grade={item.grade} />
        <span className="item-label">{item.label}</span>
        <span className="item-points">{signed(item.points)}</span>
      </div>
      <p className="item-feedback">{item.feedback}</p>
      {item.ideal_better && (
        <p className="item-better"><strong>Why the ideal choice is better.</strong> {item.ideal_better}</p>
      )}
      <Citations list={item.citations} />
    </li>
  );
}

export function Citations({ list }: { list: string[] }) {
  if (!list.length) return null;
  return (
    <p className="cites">
      <span className="cites-label">In the lectures</span>
      {list.map((c) => <Chip key={c}>{c}</Chip>)}
    </p>
  );
}

type Props = {
  move: TeachingMove | ExamMove;
  last: boolean;
  onContinue: () => void;
};

/** Shown after each submit, before the next stage appears. */
export function MoveReview({ move, last, onContinue }: Props) {
  const teaching = isTeachingMove(move);
  return (
    <section className="review-card" aria-labelledby="move-title">
      <h2 id="move-title" className="h-stage" tabIndex={-1}>{move.stage}</h2>

      {teaching ? (
        <>
          <p className="move-total">
            <strong>{signed(move.points)}</strong> of {move.max_points} points for this move
          </p>
          {move.items.length > 0 && (
            <ul className="items">
              {move.items.map((it, i) => <ItemRow key={`${it.label}-${i}`} item={it} />)}
            </ul>
          )}
          {move.justification_feedback && (
            <div className="callout callout-reasoning">
              <h3>Feedback on your reasoning</h3>
              <p>{move.justification_feedback}</p>
            </div>
          )}
        </>
      ) : (
        <div className="recorded">
          <p className="move-total">{move.note}</p>
          {move.recorded.length > 0 && (
            <ul className="recorded-list">
              {move.recorded.map((r) => <li key={r}>{r}</li>)}
            </ul>
          )}
        </div>
      )}

      {move.consequence && (
        <div className="callout callout-consequence" role="status">
          <h3>What happened to the patient</h3>
          <p>{move.consequence}</p>
        </div>
      )}

      <div className="actions">
        <button className="btn btn-primary" onClick={onContinue} autoFocus>
          {last ? "See the final review" : "Continue"}
        </button>
      </div>
    </section>
  );
}
