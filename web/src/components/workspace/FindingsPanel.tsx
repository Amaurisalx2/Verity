import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, LayoutGroup, motion, useReducedMotion } from "motion/react";
import { ChevronDown, ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { AGENTS, type FindingState, type InvestigationViewState } from "@/state/investigation";
import { cn } from "@/lib/utils";
import { StatusPill, TONE_BORDER } from "./icons";
import {
  agentLabel, auditLink, findingKey, findingStageView, firstSentence, locatorLabel, locatorPaper, severityLabel, severityTone, visibleFindings,
} from "./present";

function FindingCard({ f, runId, state }: { f: FindingState; runId: string; state: InvestigationViewState }) {
  const reduce = useReducedMotion();
  const [open, setOpen] = useState(false);
  const stage = findingStageView(f);
  const prev = useRef(f.stage);
  const [flash, setFlash] = useState<string | null>(null);
  useEffect(() => {
    if (prev.current !== f.stage) setFlash(f.stage);
    prev.current = f.stage;
  }, [f.stage]);

  const claims = state.papers[f.paper_id]?.claims ?? [];
  const reason = f.reasons[0];
  const headline = firstSentence(f.statement);
  const panelId = `finding-${f.paper_id}-${f.ref}`.replace(/[^\w-]/g, "_");
  const papers = state.paperOrder;
  const proposer = f.agent ? AGENTS[f.agent] : null;

  return (
    <motion.li layout={!reduce} data-stage={f.stage} data-finding={findingKey(f)}
      className={cn("relative overflow-hidden rounded-lg border bg-card/70 p-3", TONE_BORDER[stage.tone], stage.muted && "opacity-70")}>
      {flash === f.stage ? (
        <motion.span key={flash} aria-hidden className="pointer-events-none absolute inset-0 bg-primary/20"
          initial={reduce ? false : { opacity: 1 }} animate={{ opacity: 0 }} transition={{ duration: reduce ? 0 : 0.55 }} />
      ) : null}
      <div className="flex flex-wrap items-center gap-1.5">
        <AnimatePresence initial={false} mode="popLayout">
          <motion.span key={f.stage + (f.disposition ?? "")} initial={reduce ? false : { scale: 0.85, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
            exit={{ opacity: 0 }} transition={{ duration: reduce ? 0 : 0.3 }}>
            <StatusPill view={stage} />
          </motion.span>
        </AnimatePresence>
        <Badge tone={severityTone(f.severity)}>{severityLabel(f.severity)} severity</Badge>
        {state.paperOrder.length > 1 ? <Badge>{f.paper_id}</Badge> : null}
        {f.finding_id ? <span className="font-mono text-xs text-muted-foreground">{f.finding_id}</span> : null}
      </div>
      <h4 className={cn("m-0 mt-1.5 text-sm font-semibold", f.stage === "rejected" && "line-through decoration-1")}>{f.title || "Untitled finding"}</h4>
      {headline ? <p className="m-0 mt-0.5 text-sm text-muted-foreground">{headline}</p> : null}

      {f.stage === "needs_verification" ? (
        <p className="m-0 mt-1 text-xs text-muted-foreground">Provisional: the Evidence Guardian has not decided on this finding yet.</p>
      ) : reason && f.stage !== "verified" ? (
        <p className="m-0 mt-1 text-xs"><span className="text-muted-foreground">{f.stage === "rejected" ? "Rejected because: " : "Guardian's reason: "}</span>{reason}</p>
      ) : null}

      {f.claim_ids.length ? (
        <p className="m-0 mt-2 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
          Affects
          {f.claim_ids.map((c) => (
            <span key={c} title={claims.find((x) => x.claim_id === c)?.text} className="rounded border border-border px-1.5 py-0.5 font-mono text-foreground">{c}</span>
          ))}
        </p>
      ) : null}
      {f.locators.length ? (
        <p className="m-0 mt-1.5 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
          Evidence
          {f.locators.map((l) => (
            <Link key={l} to={auditLink(runId, locatorPaper(l, papers, f.paper_id) ?? f.paper_id, { locator: l, findingId: f.finding_id })} title={`Open ${l} in the audit screen`}
              className="inline-flex items-center gap-1 rounded-full border border-primary/50 px-2 py-0.5 font-mono text-primary no-underline hover:bg-primary/10">
              {locatorLabel(l)}
              <ExternalLink size={11} aria-hidden />
            </Link>
          ))}
        </p>
      ) : null}
      {f.contributors.length ? (
        <p className="m-0 mt-1.5 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
          Contributors
          {f.contributors.map((c) => <Badge key={c} className="text-foreground">{agentLabel(c)}</Badge>)}
        </p>
      ) : null}

      <button type="button" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((o) => !o)}
        className="mt-2 inline-flex cursor-pointer items-center gap-1 border-0 bg-transparent p-0 text-xs font-medium text-primary">
        <ChevronDown size={14} aria-hidden className={cn("transition-transform", open && "rotate-180")} />
        {open ? "Hide details" : "Show details"}
      </button>
      {open ? (
        <div id={panelId} className="mt-2 flex flex-col gap-2 border-t border-border pt-2 text-sm">
          {f.statement ? <p className="m-0">{f.statement}</p> : null}
          <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
            {f.class_ ? <><dt className="text-muted-foreground">Type</dt><dd className="m-0">{f.class_.replace(/_/g, " ")}</dd></> : null}
            {proposer ? <><dt className="text-muted-foreground">Proposed by</dt><dd className="m-0" style={{ color: proposer.accent }}>{proposer.name}</dd></> : null}
            {f.disposition ? <><dt className="text-muted-foreground">Guardian's decision</dt><dd className="m-0">{f.disposition}</dd></> : null}
            {f.confidence ? <><dt className="text-muted-foreground">Confidence</dt><dd className="m-0">{f.confidence}</dd></> : null}
          </dl>
          {f.reasons.length ? (
            <div><p className="m-0 text-xs font-semibold">Reasons</p><ul className="m-0 list-disc pl-5 text-xs">{f.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul></div>
          ) : null}
          {f.checks.length ? (
            <div><p className="m-0 text-xs font-semibold">Checks applied</p><ul className="m-0 list-disc pl-5 text-xs">{f.checks.map((r, i) => <li key={i}>{r}</li>)}</ul></div>
          ) : null}
          {f.finding_id ? (
            <Link to={auditLink(runId, f.paper_id, { findingId: f.finding_id })} className="inline-flex items-center gap-1 text-xs">
              Open this finding in the audit screen <ExternalLink size={11} aria-hidden />
            </Link>
          ) : null}
        </div>
      ) : null}
    </motion.li>
  );
}

/** Live finding cards. A finding appears as "Needs verification" and is updated in place when the Guardian settles it. */
export function FindingsPanel({ state, runId, paperId }: { state: InvestigationViewState; runId: string; paperId: string | null }) {
  const list = visibleFindings(state, paperId);
  if (list.length === 0) {
    return <p className="m-0 text-sm text-muted-foreground">
      {state.status === "done" ? "The review reported no findings." : "No findings yet. Candidate findings appear here as soon as an auditor proposes one."}
    </p>;
  }
  const open = list.filter((f) => f.stage === "needs_verification").length;
  return (
    <div className="flex flex-col gap-2">
      <p className="m-0 text-xs text-muted-foreground" aria-live="polite">
        {list.length} finding{list.length === 1 ? "" : "s"}{open ? `, ${open} awaiting verification` : ""}.
      </p>
      <LayoutGroup>
        <ul aria-label="Findings, newest first" className="m-0 flex list-none flex-col gap-2 p-0">
          {list.map((f) => <FindingCard key={findingKey(f)} f={f} runId={runId} state={state} />)}
        </ul>
      </LayoutGroup>
    </div>
  );
}
