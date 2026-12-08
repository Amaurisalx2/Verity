import type { CheckResult, Citation, Claim, Coverage, Finding } from "../../api/types";
import type { CitationRef } from "../../state/ActiveLocator";
import type { ViewMode } from "../../state/ViewMode";

// ---------- severity, class, method labels ----------

export const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;
export type Severity = (typeof SEVERITIES)[number];

export function severityRank(s: string): number {
  const i = (SEVERITIES as readonly string[]).indexOf(s);
  return i < 0 ? SEVERITIES.length : i;
}

/** Natural id order: F-2 before F-10; non-numeric parts compare as text. */
export function compareIds(a: string, b: string): number {
  const pa = a.split(/(\d+)/);
  const pb = b.split(/(\d+)/);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const x = pa[i] ?? "";
    const y = pb[i] ?? "";
    if (x === y) continue;
    if (i % 2 === 1) {
      const d = Number(x) - Number(y);
      if (d !== 0) return d;
    } else return x < y ? -1 : 1;
  }
  return 0;
}

/** Severity (critical first), then finding id. Returns a new array. */
export function sortFindings(list: readonly Finding[]): Finding[] {
  return [...list].sort((a, b) => severityRank(a.severity) - severityRank(b.severity) || compareIds(a.finding_id, b.finding_id));
}

export const CLASSES = ["verified_discrepancy", "confirmation", "methodological_concern", "missing_information", "not_run"] as const;
const CLASS_LABEL: Record<string, string> = {
  verified_discrepancy: "Verified discrepancy",
  confirmation: "Confirmation",
  methodological_concern: "Methodological concern",
  missing_information: "Missing information",
  not_run: "Not run",
};
export const classLabel = (c: string) => CLASS_LABEL[c] ?? c;

const METHOD_LABEL: Record<string, string> = {
  code_recompute: "Recomputed by code",
  text_comparison: "Text comparison",
  code_run: "Author code executed",
  llm_entailed: "Language-model entailment",
  llm_only: "Language model only",
  none: "Not independently verified",
};
export const methodLabel = (m: string) => METHOD_LABEL[m] ?? m;

export const capitalise = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);
export const confidenceLabel = (c: string) => capitalise(c);

/** "High (Recomputed by code)"; never a percentage (plan 8.2). */
export function confidenceWithMethod(f: Pick<Finding, "confidence" | "verification_method">): string {
  if (f.verification_method === "none") return "Not independently verified";
  return `${confidenceLabel(f.confidence)} (${methodLabel(f.verification_method)})`;
}

const BASE_RULE: Record<string, string> = {
  code_recompute: "base High for a recomputation; lower when inputs come from a single table extractor or vision transcription",
  code_run: "base High when the code reproduced the value, Medium when it did not",
  text_comparison: "base High for two validated running-text quotes, Medium when one side is a table cell",
  llm_entailed: "no independent computation: Medium at most",
  llm_only: "language model only: Low",
  none: "not independently verified: confidence does not apply",
};

/** The rule that produced the confidence, as readable text for the Auditor view. */
export function confidenceRule(f: Pick<Finding, "confidence" | "verification_method" | "validation">): string {
  const parts = [`Method ${methodLabel(f.verification_method)}: ${BASE_RULE[f.verification_method] ?? "see plan 8.2"}`];
  if (f.validation.skeptic === "weakened") parts.push("lowered one level because the skeptic weakened the finding");
  parts.push("never raised above the base level");
  return `${parts.join("; ")}.`;
}

export const ENTAILMENT_LABEL: Record<string, string> = { entailed: "entailed", partial: "partially entailed", not_entailed: "not entailed", skipped: "skipped" };
export const SKEPTIC_LABEL: Record<string, string> = { upheld: "upheld", weakened: "weakened", overturned: "overturned", not_run: "not run" };

// ---------- Reviewer / Auditor visibility and filters ----------

export interface FindingFilters {
  severity: string;
  class_: string;
  claim_id: string;
  status: string;
}
export const NO_FILTERS: FindingFilters = { severity: "", class_: "", claim_id: "", status: "" };

export const REVIEWER_CLASSES: readonly string[] = ["verified_discrepancy", "methodological_concern", "missing_information"];
export const REVIEWER_STATUSES: readonly string[] = ["verified"];

export function isReviewerVisible(f: Pick<Finding, "class_" | "status">): boolean {
  return REVIEWER_CLASSES.includes(f.class_) && f.status === "verified";
}

export function visibleFindings(list: readonly Finding[], mode: ViewMode): Finding[] {
  return mode === "auditor" ? [...list] : list.filter(isReviewerVisible);
}

export const classOptions = (mode: ViewMode): readonly string[] => (mode === "auditor" ? CLASSES : REVIEWER_CLASSES);
export const statusOptions = (mode: ViewMode): readonly string[] => (mode === "auditor" ? ["verified", "unverified", "dropped"] : REVIEWER_STATUSES);

/** Filters that the current view cannot show are ignored, so a mode switch never leaves an impossible filter active. */
export function effectiveFilters(f: FindingFilters, mode: ViewMode): FindingFilters {
  return {
    ...f,
    class_: f.class_ && !classOptions(mode).includes(f.class_) ? "" : f.class_,
    status: f.status && !statusOptions(mode).includes(f.status) ? "" : f.status,
  };
}

export function activeFilterCount(f: FindingFilters): number {
  return Object.values(f).filter(Boolean).length;
}

// ---------- checks ----------

export const OUTCOMES = ["pass", "fail", "error", "not_run", "not_applicable"] as const;
export const OUTCOME_LABEL: Record<string, string> = { pass: "Pass", fail: "Fail", not_applicable: "Not applicable", not_run: "Not run", error: "Error" };

export function sortChecks(list: readonly CheckResult[]): CheckResult[] {
  return [...list].sort((a, b) => compareIds(a.check_id, b.check_id));
}
export function filterChecks(list: readonly CheckResult[], outcome: string): CheckResult[] {
  return sortChecks(outcome ? list.filter((c) => c.outcome === outcome) : list);
}
export function outcomeCounts(list: readonly CheckResult[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const c of list) out[c.outcome] = (out[c.outcome] ?? 0) + 1;
  return out;
}

// ---------- key/value display of check inputs ----------

export function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "none";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  return JSON.stringify(v);
}

/** Flatten nested JSON to dotted keys: {a:{b:1},c:[{d:2}]} -> a.b, c[0].d. Arrays of scalars stay on one row. */
export function kvRows(obj: Record<string, unknown> | null | undefined): { key: string; value: string }[] {
  const rows: { key: string; value: string }[] = [];
  const walk = (v: unknown, key: string) => {
    if (Array.isArray(v)) {
      if (v.every((x) => x === null || typeof x !== "object")) rows.push({ key, value: v.map(formatValue).join(", ") || "(empty)" });
      else v.forEach((x, i) => walk(x, `${key}[${i}]`));
    } else if (v !== null && typeof v === "object") {
      const entries = Object.entries(v as Record<string, unknown>);
      if (entries.length === 0) rows.push({ key, value: "(empty)" });
      for (const [k, x] of entries) walk(x, key ? `${key}.${k}` : k);
    } else rows.push({ key, value: formatValue(v) });
  };
  if (obj) walk(obj, "");
  return rows;
}

// ---------- locator tokens in free text ----------

export type TextToken = { kind: "text"; text: string } | { kind: "locator"; locator: string };

// `P01/paper.pdf#p1/abstract/para1`, `I09-1/code/analysis.py#L1-29`
const LOCATOR_RE = /(?<![\w./-])[A-Za-z0-9][A-Za-z0-9_-]*\/[^\s#()[\]{}"'<>]+#[A-Za-z0-9_./-]*[A-Za-z0-9_]/g;

/** Split text into plain text and canonical locator tokens. Rendering is always by React text nodes. */
export function tokenizeLocators(text: string): TextToken[] {
  const out: TextToken[] = [];
  let last = 0;
  for (const m of text.matchAll(LOCATOR_RE)) {
    const start = m.index ?? 0;
    if (start > last) out.push({ kind: "text", text: text.slice(last, start) });
    out.push({ kind: "locator", locator: m[0] });
    last = start + m[0].length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

export const locatorFragment = (canonical: string) => canonical.split("#")[1] ?? canonical;

export function citationRef(c: Citation): CitationRef {
  return { locator: c.locator.canonical, role: c.role, quote: c.quote ?? null };
}
export function locatorRef(canonical: string, label?: string): CitationRef {
  return { locator: canonical, label };
}

// ---------- coverage ----------

export function coverageRatio(c: Coverage): number {
  return c.claims_total > 0 ? c.claims_independently_verified / c.claims_total : 0;
}
/** "1 of 5 claims independently verified (ratio 0.20)": the ratio always travels with its counts (plan 8.4). */
export function coverageHeadline(c: Coverage): string {
  return `${c.claims_independently_verified} of ${c.claims_total} claims independently verified (ratio ${coverageRatio(c).toFixed(2)})`;
}

export interface BarRow {
  label: string;
  value: number;
  /** Denominator shown as "value / max"; the bar scale uses it. */
  max?: number;
}
export function coverageRows(c: Coverage): BarRow[] {
  return [
    { label: "Claims independently verified", value: c.claims_independently_verified, max: c.claims_total },
    { label: "Claims text only", value: c.claims_text_only, max: c.claims_total },
    { label: "Claims not assessable", value: c.claims_not_assessable, max: c.claims_total },
    { label: "Statistical reports recomputed", value: c.stat_reports_checked, max: c.stat_reports_parsed },
    { label: "Data targets recomputed", value: c.data_targets_recomputed, max: c.data_targets_planned },
    { label: "Scripts run", value: c.scripts_run, max: c.scripts_total },
    { label: "Scripts failed to run", value: c.scripts_failed_to_run, max: c.scripts_total },
  ];
}

export const VERDICT_ORDER = ["Supported", "Partially supported", "Not supported", "Cannot be assessed"] as const;
export function verdictRows(verdicts: Record<string, number>): BarRow[] {
  const total = Object.values(verdicts).reduce((a, b) => a + b, 0);
  const known = VERDICT_ORDER.map((v) => ({ label: v, value: verdicts[v] ?? 0, max: total }));
  const extra = Object.keys(verdicts).filter((k) => !(VERDICT_ORDER as readonly string[]).includes(k)).map((k) => ({ label: k, value: verdicts[k], max: total }));
  return [...known, ...extra];
}

/** Bar width in percent of its scale (CSS only, never shown as a number). */
export function barWidth(value: number, max: number | undefined): number {
  if (!max || max <= 0 || value <= 0) return 0;
  return Math.min(100, (value / max) * 100);
}

// ---------- URL state ----------

export const TABS = ["dossier", "findings", "graph", "checks"] as const;
export type TabId = (typeof TABS)[number];

export interface PaperUrlState {
  tab: TabId;
  findingId: string | null;
  locator: string | null;
}

/** `?tab=findings&finding=F-003&locator=...` or `#finding-F-003`. A focused finding implies the Findings tab. */
export function parsePaperUrl(search: string, hash: string): PaperUrlState {
  const sp = new URLSearchParams(search);
  const hashFinding = /^#finding-(.+)$/.exec(hash);
  const findingId = sp.get("finding") || (hashFinding ? decodeURIComponent(hashFinding[1]) : null);
  const rawTab = sp.get("tab");
  const tab = (TABS as readonly string[]).includes(rawTab ?? "") ? (rawTab as TabId) : findingId ? "findings" : "dossier";
  return { tab, findingId, locator: sp.get("locator") || null };
}

export function claimText(claims: readonly Claim[], id: string): string | undefined {
  return claims.find((c) => c.claim_id === id)?.text;
}
