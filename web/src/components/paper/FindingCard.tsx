import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { CheckResult, Claim, Finding } from "../../api/types";
import { CitationChip } from "../CitationChip";
import { useViewMode } from "../../state/ViewMode";
import {
  citationRef, classLabel, confidenceRule, confidenceWithMethod, ENTAILMENT_LABEL, locatorFragment, SKEPTIC_LABEL,
} from "./logic";
import { Async, ArtifactList, KvTable, LinkedText, OutcomeBadge, SeverityBadge } from "./ui";

function ClaimChip({ id, claims }: { id: string; claims: ReadonlyMap<string, Claim> }) {
  const claim = claims.get(id);
  const loc = claim?.locators[0]?.canonical;
  if (!claim || !loc) return <span className="chip" title={claim?.text}>Claim {id}</span>;
  return (
    <CitationChip citation={{ locator: loc, label: `Claim ${id}` }}>
      Claim {id}
    </CitationChip>
  );
}

function CheckEvidence({ runId, paperId, check }: { runId: string; paperId: string; check: CheckResult }) {
  return (
    <div className="check-evidence">
      <p>
        <strong>{check.check_id}</strong> <code>{check.check_type}</code> <OutcomeBadge outcome={check.outcome} />
      </p>
      <p>{check.reason}</p>
      <div className="pp-kv-grid">
        <KvTable title="Reported" data={check.reported} />
        <KvTable title="Recomputed" data={check.recomputed} />
        <KvTable title="Tolerance rule" data={check.tolerance} />
      </div>
      <ArtifactList runId={runId} paperId={paperId} checkId={check.check_id} artifacts={check.artifacts} />
    </div>
  );
}

function FindingPanel({ runId, paperId, findingId, claims }: { runId: string; paperId: string; findingId: string; claims: ReadonlyMap<string, Claim> }) {
  const q = useQuery({ queryKey: ["finding", runId, paperId, findingId], queryFn: () => api.finding(runId, paperId, findingId) });
  return (
    <div className="finding-panel">
      <Async q={q} what={`finding ${findingId}`}>
        {(d) => {
          const byId = new Map([...claims, ...d.claims.map((c) => [c.claim_id, c] as const)]);
          return (
            <>
              <h4>Reported versus recomputed</h4>
              {d.checks.length === 0 ? <p className="muted">No check results are linked to this finding.</p> : null}
              {d.checks.map((c, i) => (
                <CheckEvidence key={`${c.check_id}-${i}`} runId={runId} paperId={paperId} check={c} />
              ))}
              <h4>Impact analysis: claims this finding can affect</h4>
              {d.impacted_claims.length === 0 ? (
                <p className="muted">No claims are affected through the evidence graph.</p>
              ) : (
                <ul className="impact">
                  {d.impacted_claims.map((id) => (
                    <li key={id}>
                      <ClaimChip id={id} claims={byId} /> {byId.get(id)?.text ?? ""}
                    </li>
                  ))}
                </ul>
              )}
            </>
          );
        }}
      </Async>
    </div>
  );
}

/** One finding. `anchor` gives it the `finding-<id>` element id used for hash links and scrolling. */
export function FindingCard({
  finding: f, runId, paperId, claims, anchor = true, focused = false,
}: { finding: Finding; runId: string; paperId: string; claims: ReadonlyMap<string, Claim>; anchor?: boolean; focused?: boolean }) {
  const [open, setOpen] = useState(false);
  const { mode } = useViewMode();
  const auditor = mode === "auditor";
  const siblings = f.citations.map(citationRef);
  const v = f.validation;
  return (
    <article id={anchor ? `finding-${f.finding_id}` : undefined} tabIndex={-1} className={`card finding${focused ? " focused" : ""}${f.status === "dropped" ? " dropped" : ""}`} aria-labelledby={`ft-${anchor ? "" : "i-"}${f.finding_id}`}>
      <header className="finding-head">
        <span className="fid">{f.finding_id}</span>
        <h4 id={`ft-${anchor ? "" : "i-"}${f.finding_id}`}>{f.title}</h4>
        <SeverityBadge severity={f.severity} />
        <span className="badge neutral">{classLabel(f.class_)}</span>
        {f.status !== "verified" ? <span className="badge warn">Status: {f.status}</span> : null}
      </header>
      <p><LinkedText text={f.statement} /></p>
      {f.status === "dropped" || f.dropped_reason ? <p className="dropped-reason"><strong>Dropped:</strong> {f.dropped_reason ?? "no reason recorded"}</p> : null}
      {f.claim_ids.length > 0 ? (
        <p className="row"><span className="label">Claims</span> {f.claim_ids.map((id) => <ClaimChip key={id} id={id} claims={claims} />)}</p>
      ) : null}
      <p className="row">
        <span className="label">Verification</span> <span>{confidenceWithMethod(f)}</span>
      </p>
      <p className="row" aria-label="Validation">
        <span className="label">Validation</span>
        <span className={`badge ${v.citation_valid ? "ok" : "bad"}`}><span aria-hidden="true">{v.citation_valid ? "✓ " : "✗ "}</span>Citations {v.citation_valid ? "validated" : "not validated"}</span>
        <span className={`badge ${v.entailment === "entailed" ? "ok" : v.entailment === "not_entailed" ? "bad" : "neutral"}`}>Entailment: {ENTAILMENT_LABEL[v.entailment] ?? v.entailment}</span>
        <span className={`badge ${v.skeptic === "upheld" ? "ok" : v.skeptic === "not_run" ? "neutral" : "warn"}`}>Skeptic: {SKEPTIC_LABEL[v.skeptic] ?? v.skeptic}</span>
      </p>
      {auditor ? <p className="muted">Confidence rule: {confidenceRule(f)}</p> : null}
      {f.citations.length > 0 ? (
        <div className="row"><span className="label">Citations</span>
          <ul className="cites">
            {f.citations.map((c, i) => (
              <li key={`${c.locator.canonical}-${i}`}>
                <CitationChip citation={siblings[i]} siblings={siblings}>{locatorFragment(c.locator.canonical)}</CitationChip>
                {auditor && c.quote ? <q className="quote">{c.quote}</q> : null}
                {auditor && c.values ? <span className="muted"> values: {Object.entries(c.values).map(([k, x]) => `${k} = ${x}`).join(", ")}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : <p className="muted">No citations (nothing was run or the information is missing).</p>}
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? "Hide" : "Show"} recomputation, artifacts and impact
      </button>
      {open ? <FindingPanel runId={runId} paperId={paperId} findingId={f.finding_id} claims={claims} /> : null}
    </article>
  );
}
