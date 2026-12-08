export type BadgeTone = "ok" | "warn" | "bad" | "neutral";
export interface BadgeSpec { tone: BadgeTone; icon: string }

/** Recommendation → tone plus an icon, so the label never depends on colour alone. */
export function recommendationBadge(rec: string): BadgeSpec {
  switch (rec) {
    case "Accept": return { tone: "ok", icon: "✔" };
    case "Minor revision": return { tone: "warn", icon: "▲" };
    case "Major revision": return { tone: "bad", icon: "▲" };
    case "Reject": return { tone: "bad", icon: "✖" };
    default: return { tone: "neutral", icon: "?" };
  }
}

export function runStatusBadge(status: string): BadgeSpec {
  switch (status) {
    case "done": return { tone: "ok", icon: "✔" };
    case "failed": return { tone: "bad", icon: "✖" };
    case "running": return { tone: "warn", icon: "◔" };
    default: return { tone: "neutral", icon: "○" };
  }
}

/** "high" → "High confidence". The confidence is a level, never a percentage (plan 8.2). */
export function confidenceText(c: string | null | undefined): string {
  if (!c) return "confidence not available";
  return `${c.charAt(0).toUpperCase()}${c.slice(1)} confidence`;
}

/** Split a papers field typed as comma, space or line separated ids. */
export function parsePaperList(text: string): string[] {
  return text.split(/[\s,;]+/).map((s) => s.trim()).filter(Boolean);
}

export function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}
