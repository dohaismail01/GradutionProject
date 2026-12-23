import type { FinalReview, MoveItem } from "../api";

export type Move = FinalReview["moves"][number];

export type IdealStep = {
  label: string;
  /** done = the student chose it, missed = left out, other = a different answer was chosen */
  status: "done" | "missed" | "other";
  /** Always the server's own words. null = the server did not send a reason for this step. */
  why: string | null;
  citations: string[];
};

export type StagePath = {
  steps: IdealStep[];
  /** Choices that were not ideal. */
  others: MoveItem[];
  /** Set when the stage asked for an order. */
  ranking: { yours: string[]; ideal: string[]; item: MoveItem } | null;
  lost: number;
};

const ORDER = "Your order: ";

export function readStage(m: Move): StagePath {
  const lost = Math.max(0, m.max_points - m.points);
  const first = m.your_choices[0];
  if (first?.label.startsWith(ORDER)) {
    return {
      steps: [],
      others: [],
      ranking: { yours: first.label.slice(ORDER.length).split(" > "), ideal: m.ideal_path.map((p) => p.replace(/^\d+\.\s*/, "")), item: first },
      lost,
    };
  }

  const good = m.your_choices.filter((c) => !c.missed && c.grade === "Ideal");
  const missed = m.your_choices.filter((c) => c.missed);
  const others = m.your_choices.filter((c) => !c.missed && c.grade !== "Ideal");
  const used = new Set<MoveItem>();

  const steps = m.ideal_path.map((label): IdealStep => {
    // An ideal step can name two equal choices: "Clopidogrel or Ticagrelor".
    const did = good.find((c) => !used.has(c) && (c.label === label || label.split(" or ").includes(c.label)));
    if (did) {
      used.add(did);
      return { label, status: "done", why: did.feedback, citations: did.citations };
    }
    const left = missed.find((c) => c.label === label);
    if (left) return { label, status: "missed", why: left.feedback.replace(`Missed ideal item: ${label}. `, ""), citations: left.citations };
    // A different answer was chosen, so the reason comes from ideal_reasons (missing on cases finished before it was added).
    const reason = m.ideal_reasons?.find((x) => x.label === label);
    return { label, status: "other", why: reason?.why ?? others.find((c) => c.ideal_better)?.ideal_better ?? null, citations: reason?.citations ?? [] };
  });
  // Any other ideal choice the student made still counts as done.
  for (const c of good) if (!used.has(c)) steps.push({ label: c.label, status: "done", why: c.feedback, citations: c.citations });

  return { steps, others, ranking: null, lost };
}

/** note says why the line is on the list, so a wrong choice never reads like advice. */
export type Topic = { lecture: string; items: { label: string; page: string | null; note: string }[] };

/** What to read again: the lecture pages behind everything missed or not ideal, grouped by lecture. */
export function toRevise(moves: Move[]): Topic[] {
  const topics = new Map<string, Topic>();
  for (const c of moves.flatMap((m) => m.your_choices)) {
    if (!c.missed && c.grade === "Ideal") continue;
    const label = c.label.startsWith(ORDER) ? "The order of your priorities" : c.label;
    const note = c.missed ? "Missed" : c.grade === "Acceptable" ? "There is a better choice" : "Wrong choice";
    for (const cite of c.citations) {
      const [, lecture, page] = /^(.*?)(?: lecture)?(?:, p\.(\d+))?$/.exec(cite) ?? [null, cite, undefined];
      const name = lecture ?? cite;
      const topic = topics.get(name) ?? { lecture: name, items: [] };
      if (!topic.items.some((i) => i.label === label)) topic.items.push({ label, page: page ?? null, note });
      topics.set(name, topic);
    }
  }
  return [...topics.values()].sort((a, b) => b.items.length - a.items.length);
}
