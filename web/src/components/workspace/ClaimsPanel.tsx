import { AlertTriangle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { InvestigationViewState } from "@/state/investigation";
import { claimGroups, evidenceLabel } from "./present";

/** Extracted claims per paper with the number of evidence edges the Research Agent mapped, and how the paper was parsed. */
export function ClaimsPanel({ state, paperId }: { state: InvestigationViewState; paperId: string | null }) {
  const groups = claimGroups(state, paperId);
  if (groups.length === 0) return <p className="m-0 text-sm text-muted-foreground">No paper has been read yet, so there are no claims.</p>;
  return (
    <div className="flex flex-col gap-4">
      {groups.map((g) => {
        const limited = g.parsed && (g.parsed.quality !== "full" || g.parsed.limitations.length > 0);
        return (
          <section key={g.paperId} aria-label={`Claims of ${g.paperId}`}>
            <h4 className="m-0 mb-1 text-sm font-semibold">{g.paperId} <span className="font-normal text-muted-foreground">· {g.claims.length} claim{g.claims.length === 1 ? "" : "s"}</span></h4>
            {g.parsed ? (
              <p className="m-0 mb-2 text-xs text-muted-foreground">
                Parsed: {g.parsed.units} text units on {g.parsed.pages} pages{g.parsed.warnings ? `, ${g.parsed.warnings} parser warning${g.parsed.warnings === 1 ? "" : "s"}` : ""}.
              </p>
            ) : null}
            {limited && g.parsed ? (
              <div role="note" className="mb-2 rounded-md border border-[#f5b84a]/50 bg-[#f5b84a]/10 p-2 text-xs">
                <p className="m-0 flex items-center gap-1 font-semibold text-[#f5b84a]"><AlertTriangle size={14} aria-hidden /> Parsed with limitations</p>
                <p className="m-0 mt-0.5">Findings about this paper may be incomplete where the text could not be read reliably.</p>
                {g.parsed.limitations.length ? <ul className="m-0 mt-1 list-disc pl-5">{g.parsed.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul> : null}
              </div>
            ) : null}
            {g.claims.length === 0 ? (
              <p className="m-0 text-sm text-muted-foreground">No claims extracted yet.</p>
            ) : (
              <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
                {g.claims.map((c) => (
                  <li key={c.claim_id} className="rounded-md border border-border bg-card/50 p-2 text-sm">
                    <div className="mb-0.5 flex flex-wrap items-center gap-1.5 text-xs">
                      <span className="font-mono font-semibold">{c.claim_id}</span>
                      {c.kind ? <Badge>{c.kind}</Badge> : null}
                      {c.quantitative ? <Badge tone="info">quantitative</Badge> : null}
                      <span className={c.evidence_edges === 0 ? "text-[#f5b84a]" : "text-muted-foreground"}>{evidenceLabel(c.evidence_edges)}</span>
                    </div>
                    <p className="m-0">{c.text}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
