import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useReducedMotion } from "motion/react";
import { api } from "@/api/client";
import type { Health } from "@/api/types";
import { LiveActivity } from "@/components/live/LiveActivity";
import { PhaseStrip } from "@/components/live/PhaseStrip";
import { ResearchTeam } from "@/components/live/ResearchTeam";
import { fleetGroups, liveSteps, planRevisions, progressOf, stripItems, teamMembers, unusedAgents } from "@/components/live/liveModel";
import { AgentSheet } from "@/components/workspace/AgentSheet";
import { AskBar } from "@/components/workspace/AskBar";
import { ClaimsPanel } from "@/components/workspace/ClaimsPanel";
import { CompletionPanel } from "@/components/workspace/CompletionPanel";
import { FeedPanel } from "@/components/workspace/FeedPanel";
import { FindingsPanel } from "@/components/workspace/FindingsPanel";
import { StatusPill, StatusIcon } from "@/components/workspace/icons";
import {
  ClarificationNotice, EmptyNotice, FailedNotice, InterruptedNotice, LoadFailure, ReconnectNotice, ScopeArea,
} from "@/components/workspace/Notices";
import { FEED_KIND_VIEW, INVESTIGATION_STATUS_VIEW, activityLine, emptyStateKind, scopeState, visibleFindings } from "@/components/workspace/present";
import { useAskVoice } from "@/components/workspace/useAskVoice";
import { useMediaQuery } from "@/components/workspace/useMediaQuery";
import { ParticleSphere } from "@/components/sphere";
import { useInvestigation } from "@/hooks/useInvestigation";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { AGENT_ORDER, agentStatus, sphereState, type AgentKey, type InvestigationViewState } from "@/state/investigation";
import { cn } from "@/lib/utils";

function PaperSwitcher({ papers, value, onChange }: { papers: string[]; value: string | null; onChange: (p: string | null) => void }) {
  if (papers.length < 2) return null;
  const btn = (active: boolean) => cn("cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium",
    active ? "border-primary bg-primary/15 text-foreground" : "border-border bg-transparent text-muted-foreground hover:text-foreground");
  return (
    <div role="group" aria-label="Show one paper or all papers" className="flex flex-wrap items-center gap-1.5">
      <button type="button" aria-pressed={value === null} className={btn(value === null)} onClick={() => onChange(null)}>All papers</button>
      {papers.map((p) => (
        <button key={p} type="button" aria-pressed={value === p} className={btn(value === p)} onClick={() => onChange(p)}>{p}</button>
      ))}
    </div>
  );
}

function ActivityLine({ state }: { state: InvestigationViewState }) {
  const item = activityLine(state);
  const view = item ? FEED_KIND_VIEW[item.kind] : null;
  return (
    <p role="status" aria-live="polite" aria-label="Current activity" className="m-0 flex min-h-6 items-center justify-center gap-2 text-center text-sm">
      {view ? <StatusIcon icon={view.icon} className="shrink-0" /> : null}
      <span className={item ? "" : "text-muted-foreground"}>{item ? item.text : "Waiting for the first event."}</span>
    </p>
  );
}

function SidePanels({ state, scoped, runId, paper, desktop, onSelectAgent, agent }: {
  state: InvestigationViewState; scoped: InvestigationViewState; runId: string; paper: string | null; desktop: boolean;
  onSelectAgent: (a: AgentKey) => void; agent: AgentKey | null;
}) {
  const findings = visibleFindings(state, paper);
  const claims = scoped.paperOrder.reduce((n, id) => n + scoped.papers[id].claims.length, 0);
  const inactive = "data-[state=inactive]:hidden";
  const trig = "border-0 bg-transparent data-[state=active]:bg-background";
  const panel = cn("mt-3", desktop ? "min-h-0 flex-1 overflow-y-auto pr-1" : "");
  const roster = <ResearchTeam members={teamMembers(scoped)} unused={unusedAgents(scoped)} fleet={fleetGroups(scoped)} revisions={planRevisions(scoped)} onSelect={onSelectAgent} selected={agent} />;
  return (
    <Tabs defaultValue="live" className={cn("flex flex-col", desktop && "min-h-0 flex-1")}>
      <TabsList className="flex w-full flex-wrap">
        {desktop ? null : <TabsTrigger value="agents" className={trig}>Agents</TabsTrigger>}
        <TabsTrigger value="live" className={trig}>Live Activity</TabsTrigger>
        <TabsTrigger value="activity" className={trig}>Log</TabsTrigger>
        <TabsTrigger value="findings" className={trig}>Findings ({findings.length})</TabsTrigger>
        <TabsTrigger value="claims" className={trig}>Claims ({claims})</TabsTrigger>
      </TabsList>
      {desktop ? null : <TabsContent value="agents" forceMount className={cn(panel, inactive)}>{roster}</TabsContent>}
      <TabsContent value="live" forceMount className={cn(panel, inactive, desktop && "overflow-hidden")}>
        <LiveActivity steps={liveSteps(scoped)} progress={progressOf(scoped)} className={desktop ? "h-full" : "h-96"} />
      </TabsContent>
      <TabsContent value="activity" forceMount className={cn(panel, inactive)}>
        <FeedPanel feed={scoped.feed} empty="No activity yet. Each step the agents take is listed here as it is recorded." />
      </TabsContent>
      <TabsContent value="findings" forceMount className={cn(panel, inactive)}><FindingsPanel state={scoped} runId={runId} paperId={paper} /></TabsContent>
      <TabsContent value="claims" forceMount className={cn(panel, inactive)}><ClaimsPanel state={scoped} paperId={paper} /></TabsContent>
    </Tabs>
  );
}

export function WorkspacePage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const replaySpeed = params.get("replay") ? Math.min(Math.max(Number(params.get("speed")) || 1, 0.25), 1000) : undefined;
  const { state, loading, error, transport, refresh } = useInvestigation(id, replaySpeed === undefined ? undefined : { speed: replaySpeed });
  const info = useQuery({ queryKey: ["run-provenance", id], queryFn: () => api.runStatus(id!), enabled: Boolean(id), retry: false });
  const provenance = info.data?.run.provenance;
  const reduce = useReducedMotion();
  const desktop = useMediaQuery("(min-width: 1024px)");
  const [paperSel, setPaperSel] = useState<string | null>(null);
  const [agent, setAgent] = useState<AgentKey | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [question, setQuestion] = useState("");

  useEffect(() => {
    let live = true;
    api.health().then((h) => live && setHealth(h), () => undefined);
    return () => { live = false; };
  }, []);
  useEffect(() => { setPaperSel(null); setAgent(null); }, [id]);

  const voice = useAskVoice({ investigationId: id, sttConfigured: health?.stt_configured, onText: setQuestion });

  if (error && !state.id) {
    return (
      <div className="verity p-6">
        <main className="mx-auto max-w-xl"><LoadFailure id={id} message={error} onRetry={() => void refresh()} /></main>
      </div>
    );
  }
  if (loading && !state.id) {
    return (
      <div className="verity p-6" aria-busy="true">
        <main className="mx-auto flex max-w-3xl flex-col gap-3" aria-label="Loading the investigation">
          <p className="m-0 text-sm text-muted-foreground" role="status">Loading the investigation…</p>
          <Skeleton className="h-24 w-full" /><Skeleton className="h-64 w-full" />
        </main>
      </div>
    );
  }

  const paper = paperSel && state.papers[paperSel] ? paperSel : null;
  const scoped = scopeState(state, paper);
  const empty = emptyStateKind(state);
  const statusView = INVESTIGATION_STATUS_VIEW[state.status];
  const agents = AGENT_ORDER.map((key) => ({ key, status: agentStatus(state, key) }));
  const side = (d: boolean) => (
    <SidePanels state={state} scoped={scoped} runId={id} paper={paper} desktop={d} onSelectAgent={setAgent} agent={agent} />
  );

  return (
    <div className="verity flex min-h-screen flex-col lg:h-screen">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border px-4 py-2.5">
        <Link to="/" className="text-lg font-semibold text-foreground no-underline">Verity</Link>
        <span className="font-mono text-xs text-muted-foreground" title="Investigation id">{id}</span>
        <StatusPill view={statusView} />
        {replaySpeed !== undefined ? <Badge tone="warn" title="The stored events are replayed at their original pace">Precomputed replay</Badge> : null}
        {provenance && provenance !== "live" ? (
          <Badge tone="warn" title={provenance === "scripted" ? "The model answers of this run were scripted or recorded for a demonstration" : "Some model answers of this run came from the response cache"}>
            {provenance === "scripted" ? "Scripted demo answers" : "Cached model answers"}
          </Badge>
        ) : null}
        <PaperSwitcher papers={state.paperOrder} value={paper} onChange={setPaperSel} />
        <nav className="ml-auto flex gap-3 text-xs" aria-label="Other screens">
          <Link to="/runs">All investigations</Link>
          <Link to={`/run/${encodeURIComponent(id)}`}>Audit screens</Link>
        </nav>
      </header>

      <main className="flex min-h-0 flex-1 flex-col gap-4 p-4 lg:grid lg:grid-cols-[320px_minmax(0,1fr)_400px] lg:gap-5 lg:p-5">
        {desktop ? (
          <aside aria-label="Agent roster" className="flex min-h-0 flex-col">
                        <div className="min-h-0 flex-1 overflow-y-auto pr-1">
              <ResearchTeam members={teamMembers(scoped)} unused={unusedAgents(scoped)} fleet={fleetGroups(scoped)} revisions={planRevisions(scoped)} onSelect={setAgent} selected={agent} />
            </div>
          </aside>
        ) : null}

        <section aria-label="Investigation" className="flex min-h-0 flex-col gap-3 lg:overflow-y-auto lg:px-1">
          <div className="relative mx-auto aspect-square w-[min(100%,260px)] shrink-0 lg:w-[min(100%,46vh,520px)] lg:min-w-[200px]">
            <ParticleSphere state={sphereState(state, { listening: voice.recording })} audioLevel={voice.level} audioBands={voice.recording ? voice.bands : undefined}
              agents={agents} reducedMotion={reduce ?? false} className="h-full w-full" />
          </div>
          <PhaseStrip dense items={stripItems(state)} />
          <ActivityLine state={scoped} />
          <div className="mx-auto flex w-full max-w-2xl flex-col gap-3 empty:hidden">
            {transport === "reconnecting" ? <ReconnectNotice /> : null}
            {state.status === "interrupted" ? <InterruptedNotice reason={state.error} runId={id} onResumed={() => void refresh()} /> : null}
            {state.status === "failed" ? <FailedNotice error={state.error} /> : null}
            {empty ? <EmptyNotice kind={empty} runId={id} /> : null}
            {state.status === "done" && state.paperOrder.length > 0 ? <CompletionPanel state={state} runId={id} /> : null}
          </div>
          <div className="mx-auto flex w-full max-w-2xl flex-col gap-3 empty:hidden">
            {state.intent?.clarification ? <ClarificationNotice text={state.intent.clarification} /> : null}
            {state.intent ? <ScopeArea intent={state.intent} /> : null}
          </div>
          {desktop ? null : <div className="mt-2">{side(false)}</div>}
        </section>

        {desktop ? <aside aria-label="Activity, findings and claims" className="flex min-h-0 flex-col">{side(true)}</aside> : null}
      </main>

      <div className="shrink-0">
        <AskBar runId={id} state={state} paperFilter={paper} voice={voice} question={question} onQuestion={setQuestion} />
      </div>
      <AgentSheet agent={agent} state={scoped} onClose={() => setAgent(null)} />
    </div>
  );
}
