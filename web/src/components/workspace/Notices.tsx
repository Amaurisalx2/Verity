import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Info, KeyRound, Loader2, RotateCcw, WifiOff } from "lucide-react";
import { api, ApiError, auth } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { IntentState } from "@/state/investigation";
import { cn } from "@/lib/utils";
import { auditLink, scopeRows, type Tone } from "./present";

const NOTICE_TONE: Record<Tone, string> = {
  neutral: "border-border bg-card/60",
  info: "border-[#6aa9ff]/50 bg-[#6aa9ff]/10",
  warn: "border-[#f5b84a]/50 bg-[#f5b84a]/10",
  bad: "border-[#ff7a85]/50 bg-[#ff7a85]/10",
  ok: "border-[#4ade80]/50 bg-[#4ade80]/10",
};

export function Notice({ tone = "neutral", icon, title, children, role }: { tone?: Tone; icon?: ReactNode; title?: string; children?: ReactNode; role?: "alert" | "status" }) {
  return (
    <div role={role} className={cn("rounded-lg border p-3 text-sm", NOTICE_TONE[tone])}>
      <div className="flex items-start gap-2">
        {icon ? <span className="mt-0.5 shrink-0">{icon}</span> : null}
        <div className="min-w-0">
          {title ? <p className="m-0 font-semibold">{title}</p> : null}
          {children}
        </div>
      </div>
    </div>
  );
}

/** The Lead Investigator's question. There is no answer flow yet, so it is labelled informational. */
export function ClarificationNotice({ text }: { text: string }) {
  return (
    <Notice tone="info" icon={<Info size={16} aria-hidden />} title="The Lead Investigator would like to know:">
      <p className="m-0 mt-0.5">{text}</p>
      <p className="m-0 mt-1 text-xs text-muted-foreground">Informational only: answering is not supported yet, so the review went ahead with its best reading of your request.</p>
    </Notice>
  );
}

/** The interpreted request in a collapsible area. */
export function ScopeArea({ intent }: { intent: IntentState }) {
  return (
    <details className="rounded-lg border border-border bg-card/50 px-3 py-2 text-sm">
      <summary className="cursor-pointer font-semibold">Scope of this review</summary>
      <dl className="m-0 mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
        {scopeRows(intent).map((r) => (
          <div key={r.label} className="contents">
            <dt className="text-muted-foreground">{r.label}</dt>
            <dd className="m-0 break-words">{r.value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

export function ReconnectNotice() {
  return (
    <Notice tone="warn" role="status" icon={<WifiOff size={16} aria-hidden />} title="Connection lost">
      <p className="m-0 text-xs">Reconnecting to the live stream. Nothing is shown twice or invented; the view resumes after the last event received.</p>
    </Notice>
  );
}

export function InterruptedNotice({ reason, runId, onResumed }: { reason: string | null; runId: string; onResumed: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const resume = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.resume(runId);
      onResumed();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Notice tone="warn" role="alert" icon={<AlertTriangle size={16} aria-hidden />} title="The investigation was interrupted">
      <p className="m-0 mt-0.5 text-xs">{reason ? `Reason: ${reason}.` : "No reason was recorded."} Work already finished is kept.</p>
      <div className="mt-2">
        <Button type="button" size="sm" onClick={() => void resume()} disabled={busy} className="text-primary-foreground!">
          {busy ? <Loader2 size={14} className="motion-safe:animate-spin" aria-hidden /> : <RotateCcw size={14} aria-hidden />}
          Resume
        </Button>
      </div>
      {error ? <p role="alert" className="m-0 mt-1 text-xs text-[#ff7a85]">Could not resume: {error}</p> : null}
    </Notice>
  );
}

export function FailedNotice({ error }: { error: string | null }) {
  return (
    <Notice tone="bad" role="alert" icon={<AlertTriangle size={16} aria-hidden />} title="The investigation failed">
      <p className="m-0 mt-0.5 break-words text-xs">{error ?? "The server did not report a reason."}</p>
      <p className="m-0 mt-1 text-xs text-muted-foreground">Whatever finished before the failure is still shown on this page.</p>
    </Notice>
  );
}

/** Nothing has been reported for this investigation: say why, honestly. */
export function EmptyNotice({ kind, runId }: { kind: "draft" | "queued" | "starting" | "legacy"; runId: string }) {
  if (kind === "legacy") return <LegacyNotice runId={runId} />;
  const text = {
    draft: "This investigation is a draft: files may have been added but it has not been started, so there is nothing to show yet.",
    queued: "This investigation is queued and has not started yet. The page updates when work begins.",
    starting: "The investigation has started; waiting for the first event.",
  }[kind];
  return (
    <Notice tone="neutral" role="status" icon={<Info size={16} aria-hidden />} title={kind === "draft" ? "Not started" : kind === "queued" ? "Queued" : "Starting"}>
      <p className="m-0 mt-0.5 text-xs">{text}</p>
      {kind === "draft" ? <p className="m-0 mt-1 text-xs"><Link to="/">Back to the start page</Link> to add files and begin.</p> : null}
    </Notice>
  );
}

/** A run with no stored live events (made before they existed): show what the audit API still knows. */
function LegacyNotice({ runId }: { runId: string }) {
  const q = useQuery({ queryKey: ["papers", runId], queryFn: () => api.papers(runId) });
  return (
    <Notice tone="info" role="status" icon={<Info size={16} aria-hidden />} title="No live progress was recorded for this run">
      <p className="m-0 mt-0.5 text-xs">This run has no stored agent activity to replay, so there are no agents, phases or live findings to show. What it produced is available in the audit screens.</p>
      {q.isLoading ? <p className="m-0 mt-2 text-xs text-muted-foreground">Loading the papers…</p> : null}
      {q.data?.length ? (
        <ul className="m-0 mt-2 flex list-none flex-col gap-1 p-0 text-xs">
          {q.data.map((p) => (
            <li key={p.paper_id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-border bg-background/50 px-2 py-1.5">
              <span><span className="font-semibold">{p.paper_id}</span>{p.title ? ` · ${p.title}` : ""}</span>
              <span className="text-muted-foreground">{p.recommendation} (confidence {p.confidence}), {p.discrepancies} discrepanc{p.discrepancies === 1 ? "y" : "ies"}</span>
              <Link to={auditLink(runId, p.paper_id)}>Open dossier</Link>
            </li>
          ))}
        </ul>
      ) : null}
      {q.isError ? <p className="m-0 mt-2 text-xs">The papers could not be loaded. <Link to={`/run/${encodeURIComponent(runId)}`}>Open the run in the audit screens</Link>.</p> : null}
      {q.data && q.data.length > 1 ? <p className="m-0 mt-2 text-xs"><Link to={`/run/${encodeURIComponent(runId)}/collection`}>Collection summary</Link></p> : null}
    </Notice>
  );
}

/** The investigation could not be loaded: unknown id (404), access token needed (401), or something else. */
export function LoadFailure({ id, message, onRetry }: { id: string; message: string; onRetry: () => void }) {
  const [status, setStatus] = useState<number | null>(null);
  const [legacy, setLegacy] = useState(false);
  const [token, setToken] = useState("");
  useEffect(() => {
    let live = true;
    api.investigation(id).then(
      () => live && setStatus(0),
      (e: unknown) => {
        const code = e instanceof ApiError ? e.status : -1;
        if (code !== 404) { if (live) setStatus(code); return; }
        // Runs made before investigations existed are unknown to /investigations but still open as runs.
        api.runStatus(id).then(() => live && setLegacy(true), () => live && setStatus(404));
      },
    );
    return () => { live = false; };
  }, [id, message]);

  if (legacy) {
    return (
      <div className="flex flex-col gap-3">
        <p className="m-0 text-sm"><span className="font-mono">{id}</span> · <Link to="/runs">All investigations</Link></p>
        <LegacyNotice runId={id} />
      </div>
    );
  }

  if (status === 404) {
    return (
      <Notice tone="bad" role="alert" icon={<AlertTriangle size={16} aria-hidden />} title="Investigation not found">
        <p className="m-0 mt-0.5 text-sm">No investigation with the id <span className="font-mono">{id}</span> exists on this server. The link may be wrong or the run may have been removed.</p>
        <p className="m-0 mt-2 text-sm"><Link to="/">Start a new investigation</Link> or <Link to="/runs">see the existing ones</Link>.</p>
      </Notice>
    );
  }
  if (status === 401) {
    return (
      <Notice tone="warn" role="alert" icon={<KeyRound size={16} aria-hidden />} title="Access token required">
        <p className="m-0 mt-0.5 text-sm">This server asks for an access token. The token is stored in this browser only.</p>
        <form className="mt-2 flex max-w-md items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (token.trim()) { auth.set(token.trim()); onRetry(); } }}>
          <label htmlFor="verity-token" className="sr-only">Access token</label>
          <Input id="verity-token" type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Access token" autoComplete="off" />
          <Button type="submit" size="sm" disabled={!token.trim()} className="text-primary-foreground!">Use token</Button>
        </form>
      </Notice>
    );
  }
  return (
    <Notice tone="bad" role="alert" icon={<AlertTriangle size={16} aria-hidden />} title="This investigation could not be loaded">
      <p className="m-0 mt-0.5 break-words text-sm">{message}</p>
      <div className="mt-2"><Button type="button" variant="outline" size="sm" onClick={onRetry}>Try again</Button></div>
    </Notice>
  );
}
