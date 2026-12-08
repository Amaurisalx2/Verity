import type { Coverage, PaperRow } from "../../api/types";

export const VERDICT_ORDER = ["Supported", "Partially supported", "Not supported", "Cannot be assessed"] as const;
export const RECOMMENDATION_ORDER = ["Accept", "Minor revision", "Major revision", "Reject", "Cannot be determined"] as const;

/** Fixed colours are only a second cue: every bar carries its name and number as text. */
export const VERDICT_COLOURS: Record<string, string> = {
  Supported: "#17794a", "Partially supported": "#b7791f", "Not supported": "#b3261e", "Cannot be assessed": "#6b7280",
};
export const RECOMMENDATION_COLOURS: Record<string, string> = {
  Accept: "#17794a", "Minor revision": "#4f8a3c", "Major revision": "#b7791f", Reject: "#b3261e", "Cannot be determined": "#6b7280",
};

export interface CountDatum { name: string; value: number }
export interface RatioDatum { name: string; value: number; total: number; label: string }

/** Known keys first in their canonical order, then any unexpected keys alphabetically; all counts kept (zeros too). */
export function orderedCounts(counts: Record<string, number>, order: readonly string[]): CountDatum[] {
  const known = order.map((name) => ({ name, value: counts[name] ?? 0 }));
  const extra = Object.keys(counts).filter((k) => !order.includes(k)).sort().map((name) => ({ name, value: counts[name] }));
  return [...known, ...extra];
}

export const verdictData = (v: Record<string, number>) => orderedCounts(v, VERDICT_ORDER);
export const recommendationData = (c: Record<string, number>) => orderedCounts(c, RECOMMENDATION_ORDER);

/** Recommendation counts derived from the paper rows (when the collection summary is not at hand). */
export function countRecommendations(rows: Pick<PaperRow, "recommendation">[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const r of rows) out[r.recommendation] = (out[r.recommendation] ?? 0) + 1;
  return out;
}

const ratioDatum = (name: string, value: number, total: number | null): RatioDatum => ({
  name, value, total: total ?? value, label: total === null ? String(value) : `${value} of ${total}`,
});

/** One bar per coverage field of plan 8.4; ratio fields show "n of total". */
export function coverageData(c: Coverage): RatioDatum[] {
  return [
    ratioDatum("Claims independently verified", c.claims_independently_verified, c.claims_total),
    ratioDatum("Claims supported by in-paper evidence only", c.claims_text_only, c.claims_total),
    ratioDatum("Claims that cannot be assessed", c.claims_not_assessable, c.claims_total),
    ratioDatum("Statistical reports recomputed", c.stat_reports_checked, c.stat_reports_parsed),
    ratioDatum("Data targets recomputed", c.data_targets_recomputed, c.data_targets_planned),
    ratioDatum("Scripts run", c.scripts_run, c.scripts_total),
    ratioDatum("Scripts that failed to run", c.scripts_failed_to_run, c.scripts_total),
  ];
}

/** "3 of 8 claims independently verified (38%)": the ratio always travels with its counts (plan 8.4). */
export function coverageSentence(c: Coverage): string {
  const pct = c.claims_total > 0 ? Math.round((c.claims_independently_verified / c.claims_total) * 100) : 0;
  return `${c.claims_independently_verified} of ${c.claims_total} claims independently verified (${pct}%)`;
}

export function coverageByPaper(rows: PaperRow[]): RatioDatum[] {
  return rows.map((r) => ratioDatum(r.paper_id, r.coverage.claims_independently_verified, r.coverage.claims_total));
}

export type VerdictRow = { paper_id: string } & Record<string, number | string>;
/** One row per paper with a numeric column per verdict, for a stacked bar. */
export function verdictsByPaper(rows: PaperRow[]): VerdictRow[] {
  return rows.map((r) => {
    const row: VerdictRow = { paper_id: r.paper_id };
    for (const k of VERDICT_ORDER) row[k] = r.verdicts[k] ?? 0;
    return row;
  });
}
