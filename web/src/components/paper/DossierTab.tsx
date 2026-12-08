import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { Claim, Dossier, Finding } from "../../api/types";
import { useViewMode } from "../../state/ViewMode";
import { CitationChip } from "../CitationChip";
import { FindingCard } from "./FindingCard";
import { citationRef, confidenceLabel, locatorFragment, locatorRef } from "./logic";
import { Async, LinkedText, RecommendationBadge, SeverityBadge, VerdictBadge } from "./ui";

type FindingMap = ReadonlyMap<string, Finding>;

function ClaimLocators({ claim }: { claim: Claim }) {
  const refs = claim.locators.map((l) => locatorRef(l.canonical));
  return (
    <>
      {refs.map((r) => (
        <CitationChip key={r.locator} citation={r} siblings={refs}>{locatorFragment(r.locator)}</CitationChip>
      ))}
    </>
  );
}

/** Finding statements of a dossier section. Auditor view expands each one to its finding card. */
function FindingRefs({ ids, findings, runId, paperId, claims }: { ids: string[]; findings: FindingMap; runId: string; paperId: string; claims: ReadonlyMap<string, Claim> }) {
  const { mode } = useViewMode();
  const [open, setOpen] = useState<Set<string>>(new Set());
  if (ids.length === 0) return <p className="muted">None.</p>;
  const toggle = (id: string) => setOpen((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return (
    <ul className="plain">
      {ids.map((id) => {
        const f = findings.get(id);
        if (!f) return <li key={id}><span className="fid">{id}</span> <span className="muted">(finding not available)</span></li>;
        const sib = f.citations.map(citationRef);
        return (
          <li key={id} className="stmt">
            <span className="fid">{id}</span> <strong>{f.title}</strong> <SeverityBadge severity={f.severity} />
            <div><LinkedText text={f.statement} />{" "}
              {f.citations.map((c, i) => <CitationChip key={i} citation={sib[i]} siblings={sib}>{locatorFragment(c.locator.canonical)}</CitationChip>)}
            </div>
            {mode === "auditor" ? (
              <>
                <button type="button" aria-expanded={open.has(id)} onClick={() => toggle(id)}>{open.has(id) ? "Hide" : "Show"} finding {id}</button>
                {open.has(id) ? <FindingCard finding={f} runId={runId} paperId={paperId} claims={claims} anchor={false} /> : null}
              </>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export function DossierTab({
  runId, paperId, dossier: d, findingHref,
}: { runId: string; paperId: string; dossier: Dossier; findingHref: (id: string) => string }) {
  const fq = useQuery({ queryKey: ["findings", runId, paperId, "all"], queryFn: () => api.findings(runId, paperId) });
  const claims = useMemo(() => new Map(d.claims.map((c) => [c.claim_id, c])), [d.claims]);
  const number = (id: string) => d.claims.findIndex((c) => c.claim_id === id) + 1;
  const verdictOf = (id: string) => d.claim_verdicts.find((v) => v.claim_id === id);
  const rec = d.recommendation;

  return (
    <div className="dossier">
      <section aria-labelledby="ds-summary">
        <h3 id="ds-summary">1. Summary</h3>
        <p><LinkedText text={d.summary} /></p>
      </section>

      <section aria-labelledby="ds-claims">
        <h3 id="ds-claims">2. Main claims</h3>
        {d.claims.length === 0 ? <p className="muted">No claims were extracted.</p> : (
          <ol className="claims">
            {d.claims.map((c) => (
              <li key={c.claim_id} id={`claim-${c.claim_id}`}>
                <span className="fid">{c.claim_id}</span> <span className="badge neutral">{c.kind}</span> {c.text}{" "}
                <ClaimLocators claim={c} />
              </li>
            ))}
          </ol>
        )}
      </section>

      <Async q={fq} what="findings">
        {(list) => {
          const findings: FindingMap = new Map(list.map((f) => [f.finding_id, f]));
          const refs = (ids: string[]) => <FindingRefs ids={ids} findings={findings} runId={runId} paperId={paperId} claims={claims} />;
          return (
            <>
              <section aria-labelledby="ds-evidence">
                <h3 id="ds-evidence">3. Evidence check</h3>
                {d.claims.length === 0 ? <p className="muted">No claims to check.</p> : null}
                <ol className="claims">
                  {d.claims.map((c) => {
                    const v = verdictOf(c.claim_id);
                    return (
                      <li key={c.claim_id}>
                        <p>
                          <span className="fid">Claim {number(c.claim_id)}</span> {c.text}{" "}
                          {v ? <VerdictBadge verdict={v.verdict} /> : <span className="badge neutral">No verdict</span>}
                          {v ? <span className="muted"> Confidence: {confidenceLabel(v.confidence)}</span> : null}
                        </p>
                        {v ? <p className="rationale"><LinkedText text={v.rationale} /></p> : null}
                        {v ? refs(v.finding_ids) : null}
                      </li>
                    );
                  })}
                </ol>
              </section>

              <section aria-labelledby="ds-data">
                <h3 id="ds-data">4. Data and code check</h3>
                <h4>Verified</h4>{refs(d.data_code_check.verified)}
                <h4>Failed</h4>{refs(d.data_code_check.failed)}
                <h4>Could not be run</h4>
                {d.data_code_check.not_run.length === 0 ? <p className="muted">None.</p> : (
                  <ul className="plain">{d.data_code_check.not_run.map((n, i) => <li key={i}><strong>{n.what}</strong>: {n.reason}</li>)}</ul>
                )}
              </section>

              <section aria-labelledby="ds-gaps">
                <h3 id="ds-gaps">5. Reporting gaps</h3>
                <h4>Documented problems</h4>{refs(d.reporting_gaps_documented)}
                <h4>Missing information</h4>{refs(d.reporting_gaps_missing)}
              </section>

              <section aria-labelledby="ds-questions">
                <h3 id="ds-questions">6. Questions for the authors</h3>
                {d.author_questions.length === 0 ? <p className="muted">None.</p> : (
                  <ol>
                    {d.author_questions.map((q, i) => (
                      <li key={i}>
                        <LinkedText text={q.question} />{" "}
                        {q.finding_ids.map((id) => <Link key={id} className="chip" to={findingHref(id)}>{id}</Link>)}
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            </>
          );
        }}
      </Async>

      <section aria-labelledby="ds-rec">
        <h3 id="ds-rec">7. Recommendation</h3>
        <p><RecommendationBadge label={rec.label} /> <span>Confidence: {confidenceLabel(rec.confidence)}</span></p>
        <p>
          Driving findings:{" "}
          {rec.drivers.length === 0 ? <span className="muted">none</span> : rec.drivers.map((id) => <Link key={id} className="chip" to={findingHref(id)}>{id}</Link>)}
        </p>
        {rec.reason ? <p>{rec.reason}</p> : null}
      </section>
    </div>
  );
}
