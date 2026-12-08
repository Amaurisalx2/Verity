import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileText, History, Play, Plus, ShieldCheck } from "lucide-react";
import { api, ApiError } from "@/api/client";
import type { Health, RunInfo } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusPill } from "@/components/workspace/icons";
import { INVESTIGATION_STATUS_VIEW } from "@/components/workspace/present";

const PROVENANCE: Record<RunInfo["provenance"], string | null> = { live: null, cached: "Cached model answers", scripted: "Scripted demo answers" };

export function formatWhen(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "Unknown date" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** The instruction a run was started with, shortened for a card; null when the run had none. */
export function instructionOf(r: Pick<RunInfo, "options">): string | null {
  const text = typeof r.options.instruction === "string" ? r.options.instruction.trim() : "";
  return text ? (text.length > 140 ? `${text.slice(0, 137)}…` : text) : null;
}

function Card({ run }: { run: RunInfo }) {
  const instruction = instructionOf(run);
  const prov = PROVENANCE[run.provenance];
  const finished = run.status === "done";
  return (
    <li className="flex flex-col gap-3 rounded-xl border border-border bg-card/70 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <StatusPill view={INVESTIGATION_STATUS_VIEW[run.status]} />
        {prov ? <Badge tone="warn">{prov}</Badge> : null}
        <time className="ml-auto text-xs text-muted-foreground" dateTime={run.created_at}>{formatWhen(run.created_at)}</time>
      </div>
      <div className="min-w-0">
        <p className="m-0 flex items-center gap-1.5 text-sm font-semibold">
          <FileText aria-hidden size={14} className="shrink-0 text-muted-foreground" />
          {run.papers} {run.papers === 1 ? "paper" : "papers"}
        </p>
        <p className="m-0 mt-1 text-sm text-muted-foreground">{instruction ? `“${instruction}”` : "No instruction: a full review."}</p>
        <p className="m-0 mt-1 font-mono text-xs text-muted-foreground">{run.run_id}</p>
      </div>
      <div className="mt-auto flex flex-wrap gap-2">
        <Button asChild size="sm"><Link to={`/i/${encodeURIComponent(run.run_id)}`}>Open</Link></Button>
        {finished ? (
          <Button asChild size="sm" variant="outline">
            <Link to={`/i/${encodeURIComponent(run.run_id)}?replay=1&speed=2`}><Play aria-hidden size={13} />Replay</Link>
          </Button>
        ) : null}
        {finished ? (
          <Button asChild size="sm" variant="ghost">
            <Link to={`/run/${encodeURIComponent(run.run_id)}`}><ShieldCheck aria-hidden size={13} />Audit screens</Link>
          </Button>
        ) : null}
      </div>
    </li>
  );
}

/** What the next real test depends on, in one line: model keys, the code sandbox and speech to text. */
export function healthFacts(h: Health): { label: string; ok: boolean; detail: string }[] {
  const keys = Object.entries(h.keys_present);
  const have = keys.filter(([, v]) => v).length;
  return [
    { label: "Model keys", ok: have === keys.length && keys.length > 0, detail: `${have} of ${keys.length} set` },
    { label: "Code sandbox", ok: h.sandbox_usable, detail: h.sandbox_usable ? "ready" : h.sandbox_reason || "unavailable" },
    { label: "Speech to text", ok: Boolean(h.stt_configured), detail: h.stt_configured ? "server" : "browser or typing" },
  ];
}

function HealthLine() {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health });
  if (!q.data) return null;
  return (
    <ul aria-label="Server status" className="m-0 mt-4 flex list-none flex-wrap gap-2 p-0">
      {healthFacts(q.data).map((f) => (
        <li key={f.label} title={f.detail}>
          <Badge tone={f.ok ? "ok" : "warn"}>{f.ok ? "✓" : "!"} {f.label}: {f.detail}</Badge>
        </li>
      ))}
    </ul>
  );
}

/** Earlier investigations, in the same dark design as the rest of the command center. */
/** Drafts that never received a paper are abandoned set-ups, so they are hidden unless asked for. */
export const isEmptyDraft = (r: Pick<RunInfo, "status" | "papers">) => r.status === "draft" && r.papers === 0;

export function InvestigationsPage() {
  const q = useQuery({ queryKey: ["runs"], queryFn: api.runs });
  const [showEmpty, setShowEmpty] = useState(false);
  const empty = (q.data ?? []).filter(isEmptyDraft).length;
  const rows = (q.data ?? []).filter((r) => showEmpty || !isEmptyDraft(r));
  return (
    <div className="verity px-4 pb-16">
      <header className="mx-auto flex w-full max-w-5xl items-center gap-3 pt-5">
        <Link to="/" className="flex items-center gap-1.5 text-sm text-muted-foreground no-underline hover:text-foreground">
          <ArrowLeft aria-hidden size={16} />Verity
        </Link>
        <h1 className="m-0 ml-2 flex items-center gap-2 text-xl font-semibold"><History aria-hidden size={20} />Investigations</h1>
        <Button asChild size="sm" className="ml-auto"><Link to="/"><Plus aria-hidden size={14} />New investigation</Link></Button>
      </header>
      <main className="mx-auto mt-6 w-full max-w-5xl">
        <HealthLine />
        {q.isLoading ? (
          <div className="grid gap-3 sm:grid-cols-2" aria-busy="true"><Skeleton className="h-40" /><Skeleton className="h-40" /></div>
        ) : q.isError ? (
          <p role="alert" className="rounded-lg border border-[var(--v-bad)] bg-card p-3 text-sm text-[var(--v-bad)]">
            Could not load investigations{q.error instanceof ApiError && q.error.status === 401 ? ": this server needs an access token (enter it on the start screen)" : `: ${q.error instanceof Error ? q.error.message : "unknown error"}`}.
          </p>
        ) : rows.length > 0 ? (
          <>
            <ul className="m-0 grid list-none gap-3 p-0 sm:grid-cols-2 lg:grid-cols-3">{rows.map((r) => <Card key={r.run_id} run={r} />)}</ul>
            {empty > 0 ? (
              <Button variant="ghost" size="sm" className="mt-4" aria-pressed={showEmpty} onClick={() => setShowEmpty((v) => !v)}>
                {showEmpty ? "Hide" : "Show"} {empty} empty draft{empty === 1 ? "" : "s"}
              </Button>
            ) : null}
          </>
        ) : (
          <div className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
            <p className="m-0">No investigations yet.</p>
            <Button asChild className="mt-3"><Link to="/">Start the first one</Link></Button>
          </div>
        )}
      </main>
    </div>
  );
}
