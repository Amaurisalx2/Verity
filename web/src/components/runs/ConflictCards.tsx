import { useQueries } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { Relation } from "../../api/types";
import { claimMatches, conflictGroups, paperLocatorPath, typeLabel } from "./collectionLogic";
import "./runs.css";

export function ConflictCards({ runId, relations }: { runId: string; relations: Relation[] }) {
  const groups = conflictGroups(relations);
  const paperIds = [...new Set(groups.flatMap((g) => g.relation.paper_ids))];
  const claimQueries = useQueries({
    queries: paperIds.map((pid) => ({ queryKey: ["claims", runId, pid], queryFn: () => api.claims(runId, pid) })),
  });
  const claimsOf = new Map(paperIds.map((pid, i) => [pid, claimQueries[i]]));

  if (groups.length === 0) return <p>No conflicting or subgroup-difference relations were found.</p>;
  return (
    <div>
      {groups.map(({ relation, sides }) => (
        <section key={relation.relation_id} className="card" aria-labelledby={`conf-${relation.relation_id}`}>
          <h4 id={`conf-${relation.relation_id}`}>
            {relation.relation_id}: {typeLabel(relation.type)} between {relation.paper_ids.join(" and ")}{" "}
            <span className="muted">(confidence {relation.confidence}, detected by {relation.method.replace(/_/g, " ")})</span>
          </h4>
          <div className="conflict-grid">
            {sides.map((side) => {
              const q = claimsOf.get(side.paper_id);
              const texts = side.claim_ids.map((cid) => ({
                cid,
                claim: q?.data?.find((c) => claimMatches(c.claim.claim_id, cid, side.paper_id))?.claim,
              }));
              const locator = side.locators[0] ?? texts.find((t) => t.claim?.locators[0])?.claim?.locators[0]?.canonical;
              return (
                <article key={side.paper_id} className="conflict-card" aria-label={`Paper ${side.paper_id}`}>
                  <h5 style={{ margin: 0 }}>Paper {side.paper_id}</h5>
                  {q?.isPending ? <p role="status" className="muted">Loading claim text…</p> : null}
                  {q?.isError ? <p role="alert" className="muted">Claim text unavailable: {q.error.message}</p> : null}
                  {texts.map(({ cid, claim }) => (
                    <div key={cid}>
                      <p className="muted" style={{ margin: ".3rem 0 0" }}>Claim {cid}{claim ? ` (${claim.kind})` : ""}</p>
                      {claim ? <blockquote>{claim.text}</blockquote> : null}
                    </div>
                  ))}
                  {side.directions.map((d) => (
                    <p key={d.claim_id} className="direction">Direction: {d.text}</p>
                  ))}
                  {side.directions.length === 0 ? <p className="muted">{relation.explanation}</p> : null}
                  {side.locators.map((l) => <p key={l} style={{ margin: ".2rem 0" }}><code>{l}</code></p>)}
                  {locator ? (
                    <Link className="btn open" to={paperLocatorPath(runId, locator, side.paper_id)}>Open {side.paper_id} at this source</Link>
                  ) : <p className="muted">No locator was cited for this paper.</p>}
                </article>
              );
            })}
          </div>
          <p>{relation.explanation}</p>
        </section>
      ))}
    </div>
  );
}
