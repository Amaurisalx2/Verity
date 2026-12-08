import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { CheckResult } from "../../api/types";
import { useViewMode } from "../../state/ViewMode";
import { CitationChip } from "../CitationChip";
import { filterChecks, locatorFragment, locatorRef, OUTCOME_LABEL, OUTCOMES, outcomeCounts } from "./logic";
import { Async, ArtifactList, KvTable, OutcomeBadge } from "./ui";

function CheckRow({ runId, paperId, check }: { runId: string; paperId: string; check: CheckResult }) {
  const [open, setOpen] = useState(false);
  const targets = check.targets.map((t) => locatorRef(t.canonical));
  return (
    <li className="card check">
      <div className="finding-head">
        <span className="fid">{check.check_id}</span>
        <code>{check.check_type}</code>
        <OutcomeBadge outcome={check.outcome} />
      </div>
      <p>{check.reason}</p>
      {targets.length > 0 ? (
        <p className="row"><span className="label">Targets</span>
          {targets.map((t) => <CitationChip key={t.locator} citation={t} siblings={targets}>{locatorFragment(t.locator)}</CitationChip>)}
        </p>
      ) : null}
      <p className="muted">{check.artifacts.length} artifact{check.artifacts.length === 1 ? "" : "s"}</p>
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)}>{open ? "Hide" : "Show"} recomputation inputs and artifacts</button>
      {open ? (
        <div className="finding-panel">
          <div className="pp-kv-grid">
            <KvTable title="Reported" data={check.reported} />
            <KvTable title="Recomputed" data={check.recomputed} />
            <KvTable title="Tolerance rule" data={check.tolerance} />
          </div>
          <ArtifactList runId={runId} paperId={paperId} checkId={check.check_id} artifacts={check.artifacts} />
        </div>
      ) : null}
    </li>
  );
}

export function ChecksTab({ runId, paperId }: { runId: string; paperId: string }) {
  const { mode, setMode } = useViewMode();
  const [outcome, setOutcome] = useState("");
  const q = useQuery({ queryKey: ["checks", runId, paperId], queryFn: () => api.checks(runId, paperId), enabled: mode === "auditor" });
  const data = q.data;
  const counts = useMemo(() => (data ? outcomeCounts(data) : {}), [data]);
  const shown = useMemo(() => (data ? filterChecks(data, outcome) : []), [data, outcome]);

  if (mode !== "auditor")
    return (
      <div className="card">
        <p>Check results are part of the Auditor view. The Reviewer view shows only what would be sent to the authors.</p>
        <button type="button" className="primary" onClick={() => setMode("auditor")}>Switch to Auditor view</button>
      </div>
    );
  return (
    <Async q={q} what="checks">
      {(all) => (
        <div>
          <div className="filters">
            <label className="filter">
              <span>Outcome</span>
              <select value={outcome} onChange={(e) => setOutcome(e.target.value)}>
                <option value="">All ({all.length})</option>
                {OUTCOMES.map((o) => <option key={o} value={o}>{OUTCOME_LABEL[o]} ({counts[o] ?? 0})</option>)}
              </select>
            </label>
          </div>
          <p className="muted" role="status">{shown.length} of {all.length} checks shown.</p>
          {shown.length === 0 ? <p className="card">No checks match.</p> : <ul className="plain">{shown.map((c, i) => <CheckRow key={`${c.check_id}-${i}`} runId={runId} paperId={paperId} check={c} />)}</ul>}
        </div>
      )}
    </Async>
  );
}
