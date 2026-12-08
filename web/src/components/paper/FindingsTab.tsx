import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { Claim } from "../../api/types";
import { useViewMode } from "../../state/ViewMode";
import { FindingCard } from "./FindingCard";
import {
  activeFilterCount, classLabel, classOptions, effectiveFilters, NO_FILTERS, SEVERITIES, sortFindings, statusOptions, visibleFindings,
  type FindingFilters,
} from "./logic";
import { Async } from "./ui";

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; text: string }[] }) {
  return (
    <label className="filter">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">All</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.text}</option>)}
      </select>
    </label>
  );
}

export function FindingsTab({
  runId, paperId, claims, focusId, focusKey,
}: { runId: string; paperId: string; claims: readonly Claim[]; focusId: string | null; focusKey: string }) {
  const { mode, setMode } = useViewMode();
  const [raw, setRaw] = useState<FindingFilters>(NO_FILTERS);
  const filters = effectiveFilters(raw, mode);
  const set = (k: keyof FindingFilters) => (v: string) => setRaw((f) => ({ ...f, [k]: v }));
  const claimMap = useMemo(() => new Map(claims.map((c) => [c.claim_id, c])), [claims]);

  const q = useQuery({
    queryKey: ["findings", runId, paperId, filters],
    queryFn: () => api.findings(runId, paperId, { severity: filters.severity, class: filters.class_, claim_id: filters.claim_id, status: filters.status }),
  });
  const shown = useMemo(() => (q.data ? sortFindings(visibleFindings(q.data, mode)) : []), [q.data, mode]);
  const hidden = q.data ? q.data.length - shown.length : 0;
  const focusedShown = focusId !== null && shown.some((f) => f.finding_id === focusId);

  useEffect(() => {
    if (!focusId || !focusedShown) return;
    const el = document.getElementById(`finding-${focusId}`);
    if (!el) return;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.focus({ preventScroll: true });
  }, [focusId, focusKey, focusedShown]);

  return (
    <div>
      <form className="filters" onSubmit={(e) => e.preventDefault()} aria-label="Finding filters">
        <Select label="Severity" value={filters.severity} onChange={set("severity")} options={SEVERITIES.map((s) => ({ value: s, text: s }))} />
        <Select label="Class" value={filters.class_} onChange={set("class_")} options={classOptions(mode).map((c) => ({ value: c, text: classLabel(c) }))} />
        <Select label="Claim" value={filters.claim_id} onChange={set("claim_id")} options={claims.map((c) => ({ value: c.claim_id, text: `${c.claim_id}: ${c.text.slice(0, 60)}` }))} />
        <Select label="Status" value={filters.status} onChange={set("status")} options={statusOptions(mode).map((s) => ({ value: s, text: s }))} />
        <button type="button" disabled={activeFilterCount(filters) === 0} onClick={() => setRaw(NO_FILTERS)}>Clear filters</button>
      </form>
      <Async q={q} what="findings">
        {() => (
          <>
            <p className="muted" role="status">
              {shown.length} finding{shown.length === 1 ? "" : "s"} shown, sorted by severity then id.
              {hidden > 0 ? ` ${hidden} more (confirmations, not-run items, unverified or dropped) ${hidden === 1 ? "is" : "are"} hidden in Reviewer view.` : ""}
              {hidden > 0 ? <> <button type="button" onClick={() => setMode("auditor")}>Switch to Auditor view</button></> : null}
            </p>
            {focusId && !focusedShown ? (
              <p role="alert" className="card paper-error">
                Finding {focusId} is not in the current list (hidden by the view or the filters).{" "}
                <button type="button" onClick={() => { setRaw(NO_FILTERS); setMode("auditor"); }}>Clear filters and show everything</button>
              </p>
            ) : null}
            {shown.length === 0 ? <p className="card">No findings match.</p> : null}
            {shown.map((f) => (
              <FindingCard key={f.finding_id} finding={f} runId={runId} paperId={paperId} claims={claimMap} focused={f.finding_id === focusId} />
            ))}
          </>
        )}
      </Async>
    </div>
  );
}
