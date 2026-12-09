/**
 * The investigation as the viewer knows it: a pure fold of the persisted event stream (product spec 9.6).
 * Every panel and the sphere read this state and nothing else, so a page refresh that replays the stored events reaches
 * the same screen, and nothing is displayed that the backend did not report.
 */

export type AgentKey =
  | "lead_investigator" | "research" | "methodology" | "statistical" | "data" | "reproducibility" | "evidence_guardian"
  | "dossier_writer";
export type PhaseKey = "investigation" | "verification" | "dossier";
export type Phase = "idle" | PhaseKey | "complete";
export type TaskStatus = "queued" | "working" | "completed" | "partial" | "failed" | "blocked" | "not_applicable" | "needs_review";
export type AgentStatus = "idle" | "queued" | "working" | "waiting" | "completed" | "needs_review" | "failed" | "blocked" | "not_applicable";
export type InvestigationStatus = "draft" | "queued" | "running" | "interrupted" | "done" | "failed";
export type FindingStage = "needs_verification" | "verified" | "revised" | "rejected";
export type SphereState = "idle" | "listening" | "thinking" | "deploying" | "investigating" | "complete" | "error";

export const AGENT_ORDER: AgentKey[] = [
  "lead_investigator", "research", "methodology", "statistical", "data", "reproducibility", "evidence_guardian", "dossier_writer",
];

export const AGENTS: Record<AgentKey, { name: string; responsibility: string; accent: string }> = {
  lead_investigator: { name: "Lead Investigator", accent: "#e6edf7", responsibility: "Interprets the request, plans the review and coordinates the other agents." },
  research: { name: "Research Agent", accent: "#5b9dff", responsibility: "Reads the paper, extracts the central claims and maps each to its evidence." },
  methodology: { name: "Methodology Auditor", accent: "#2dd4bf", responsibility: "Assesses study design and methodological reporting against the claims." },
  statistical: { name: "Statistical Auditor", accent: "#a78bfa", responsibility: "Recomputes reported statistics and checks numerical consistency." },
  data: { name: "Data Auditor", accent: "#4ade80", responsibility: "Inspects supplied datasets and recomputes reported values from them." },
  reproducibility: { name: "Reproducibility Agent", accent: "#fb923c", responsibility: "Reviews supplied code and runs it in an isolated sandbox." },
  evidence_guardian: { name: "Evidence Guardian", accent: "#f472b6", responsibility: "Validates citations, challenges findings and decides what is reported." },
  dossier_writer: { name: "Dossier Writer", accent: "#e3b341", responsibility: "Writes the dossier from the validated findings." },
};

export const PHASES: { key: PhaseKey; label: string }[] = [
  { key: "investigation", label: "Investigation" },
  { key: "verification", label: "Evidence & Verification" },
  { key: "dossier", label: "Dossier Generation" },
];

const DEFAULT_TITLES: Record<string, string> = {
  ingest: "Parse and index the paper and its files", claims: "Extract the central claims", plan: "Plan the review",
  stat: "Check statistics and arithmetic", data: "Inspect data and recompute reported values", code: "Review and run the supplied code",
  method: "Audit methodology", evidence: "Map claims to evidence", guardian: "Validate, challenge and merge findings",
  writers: "Write the summary and author questions",
};
const TASK_PHASE: Record<string, PhaseKey> = {
  ingest: "investigation", claims: "investigation", plan: "investigation", stat: "verification", data: "verification",
  code: "verification", method: "verification", evidence: "verification", guardian: "verification", writers: "dossier",
};

/** One event of `/api/runs/{id}/events`. Fields not listed here are ignored. */
export interface InvestigationEvent {
  seq?: number;
  type: string;
  ts?: number;
  paper_id?: string | null;
  [key: string]: unknown;
}

export interface TaskState {
  task_id: string;
  paper_id: string;
  agent: AgentKey;
  key: string;
  stage: string;
  phase: PhaseKey;
  title: string;
  status: TaskStatus;
  reason: string | null;
  errors: string[];
  outputs: Record<string, unknown>;
  seconds: number | null;
}

export interface FindingState {
  ref: string;
  paper_id: string;
  stage: FindingStage;
  finding_id: string | null;
  title: string;
  statement: string;
  severity: string;
  class_: string;
  claim_ids: string[];
  locators: string[];
  agent: AgentKey | null;
  contributors: string[];
  disposition: string | null;
  reasons: string[];
  checks: string[];
  confidence: string | null;
  detected_seq: number;
  settled_seq: number | null;
}

export interface ClaimItem { claim_id: string; text: string; kind: string; quantitative: boolean; evidence_edges: number | null }

export interface PlannedTaskState { key: string; agent: AgentKey; action: "run" | "skip" | "blocked" | "not_applicable"; reason: string | null }

export type FleetAction = "search" | "read" | "checks" | "finish";
export interface FleetStep { n: number; action: string; detail: string }
/** One sub-agent of the fleet: an investigator per claim, a skeptic per finding. */
export interface FleetInstance {
  agent: string; instance: string; task: string; status: "working" | "done" | "failed"; steps: FleetStep[];
  outcome?: string; summary?: string;
}
export interface PlanRevision { reason: string; action: string }

/** Display name of a fleet agent kind, e.g. "Investigator". */
export const fleetKindName = (agent: string): string => (agent ? agent.charAt(0).toUpperCase() + agent.slice(1) : "Agent");

export interface PaperProgressState {
  paper_id: string;
  phases: Record<PhaseKey, "pending" | "running" | "done">;
  claims: ClaimItem[];
  plan: PlannedTaskState[] | null;
  parsed: { units: number; pages: number; warnings: number; quality: string; limitations: string[] } | null;
  outcome: { recommendation: string; confidence: string; verified_findings: number; discrepancies: number } | null;
  finished: boolean;
  fleet: FleetInstance[];
  revisions: PlanRevision[];
}

export interface FeedItem {
  seq: number;
  ts: number | null;
  kind: "milestone" | "agent" | "finding" | "error";
  text: string;
  agent?: AgentKey;
  paper_id?: string;
  ref?: string;
  /** Set on fleet lines so the Live Activity path can draw them; agent.step never produces a feed item. */
  fleet?: { kind: "spawned" | "finished" | "revised"; agent?: string; instance?: string; outcome?: string };
}

export interface UploadedFile { file_id: string; name: string; paper_id: string | null; role: string; size: number; kind: string; status: string; detail: string }

export interface IntentState {
  instruction: string; source: string; depth: string; focus: string[]; skip: string[]; clarification: string | null; interpreted_by: string;
}

export interface InvestigationViewState {
  id: string | null;
  status: InvestigationStatus;
  announced: boolean; // `investigation.started` or the first paper event was seen: the work is under way
  intent: IntentState | null;
  files: UploadedFile[];
  papers: Record<string, PaperProgressState>;
  paperOrder: string[];
  tasks: Record<string, TaskState>;
  findings: Record<string, FindingState>;
  findingOrder: string[];
  feed: FeedItem[];
  collection: "pending" | "running" | "done";
  transcript: string | null;
  lastSeq: number;
  error: string | null;
}

export const initialState = (): InvestigationViewState => ({
  id: null, status: "draft", announced: false, intent: null, files: [], papers: {}, paperOrder: [], tasks: {}, findings: {},
  findingOrder: [], feed: [], collection: "pending", transcript: null, lastSeq: 0, error: null,
});

const FEED_LIMIT = 300;
const isAgent = (v: unknown): v is AgentKey => typeof v === "string" && v in AGENTS;
const str = (v: unknown, d = ""): string => (typeof v === "string" ? v : d);
const num = (v: unknown): number | null => (typeof v === "number" ? v : null);
const strs = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);

const emptyPaper = (paper_id: string): PaperProgressState => ({
  paper_id, phases: { investigation: "pending", verification: "pending", dossier: "pending" }, claims: [], plan: null, parsed: null,
  outcome: null, finished: false, fleet: [], revisions: [],
});

function withPaper(s: InvestigationViewState, id: string, f: (p: PaperProgressState) => PaperProgressState): InvestigationViewState {
  const base = s.papers[id] ?? emptyPaper(id);
  return {
    ...s, papers: { ...s.papers, [id]: f(base) }, paperOrder: s.papers[id] ? s.paperOrder : [...s.paperOrder, id],
  };
}

function pushFeed(s: InvestigationViewState, item: FeedItem): InvestigationViewState {
  const feed = s.feed.length >= FEED_LIMIT ? [...s.feed.slice(s.feed.length - FEED_LIMIT + 1), item] : [...s.feed, item];
  return { ...s, feed };
}

function summarize(outputs: Record<string, unknown>): string {
  const parts: string[] = [];
  const pick = (k: string, label: string) => {
    if (typeof outputs[k] === "number") parts.push(`${outputs[k]} ${label}`);
  };
  pick("claims", "claims"); pick("units", "text units"); pick("checks", "checks"); pick("passed", "passed"); pick("failed", "failed");
  pick("findings", "findings"); pick("verified", "verified"); pick("candidates", "candidate findings"); pick("questions", "author questions");
  return parts.length ? ` (${parts.join(", ")})` : "";
}

const agentName = (a: unknown) => (isAgent(a) ? AGENTS[a].name : "An agent");

function upsertTask(s: InvestigationViewState, ev: InvestigationEvent, patch: Partial<TaskState>): InvestigationViewState {
  const id = str(ev.task_id);
  if (!id) return s;
  const old = s.tasks[id];
  const key = str(ev.key, old?.key ?? "");
  const agent = isAgent(ev.agent) ? ev.agent : old?.agent ?? "research";
  const task: TaskState = {
    task_id: id, paper_id: str(ev.paper_id, old?.paper_id ?? ""), agent, key, stage: str(ev.stage, old?.stage ?? ""),
    phase: (str(ev.phase) as PhaseKey) || old?.phase || TASK_PHASE[key] || "verification",
    title: str(ev.title, old?.title ?? DEFAULT_TITLES[key] ?? key), status: old?.status ?? "queued", reason: old?.reason ?? null,
    errors: old?.errors ?? [], outputs: old?.outputs ?? {}, seconds: old?.seconds ?? null, ...patch,
  };
  return { ...s, tasks: { ...s.tasks, [id]: task } };
}

function settleFinding(s: InvestigationViewState, ev: InvestigationEvent, stage: FindingStage): InvestigationViewState {
  const ref = str(ev.ref);
  if (!ref) return s;
  const old = s.findings[ev.paper_id + ":" + ref];
  const id = ev.paper_id + ":" + ref;
  const f: FindingState = {
    ref, paper_id: str(ev.paper_id), stage, finding_id: (ev.finding_id as string | null) ?? old?.finding_id ?? null,
    title: str(ev.title, old?.title ?? ""), statement: old?.statement ?? "", severity: str(ev.severity, old?.severity ?? "info"),
    class_: str(ev.class_, old?.class_ ?? ""), claim_ids: ev.claim_ids ? strs(ev.claim_ids) : old?.claim_ids ?? [],
    locators: ev.locators ? strs(ev.locators) : old?.locators ?? [], agent: old?.agent ?? null,
    contributors: ev.contributors ? strs(ev.contributors) : old?.contributors ?? [], disposition: str(ev.disposition) || old?.disposition || null,
    reasons: ev.reasons ? strs(ev.reasons) : old?.reasons ?? [], checks: ev.checks ? strs(ev.checks) : old?.checks ?? [],
    confidence: str(ev.confidence) || old?.confidence || null, detected_seq: old?.detected_seq ?? ev.seq ?? 0, settled_seq: ev.seq ?? null,
  };
  return { ...s, findings: { ...s.findings, [id]: f }, findingOrder: old ? s.findingOrder : [...s.findingOrder, id] };
}

/** Insert or update one fleet instance; events can interleave or arrive without their `agent.spawned`, so every case upserts. */
function withFleet(s: InvestigationViewState, pid: string, agent: string, instance: string, f: (i: FleetInstance) => FleetInstance): InvestigationViewState {
  return withPaper(s, pid, (p) => {
    const at = p.fleet.findIndex((i) => i.agent === agent && i.instance === instance);
    const base: FleetInstance = at >= 0 ? p.fleet[at] : { agent, instance, task: "", status: "working", steps: [] };
    const next = f(base);
    return { ...p, fleet: at >= 0 ? p.fleet.map((i, k) => (k === at ? next : i)) : [...p.fleet, next] };
  });
}

/** Pure reduction of one event. Replaying the whole stream over `initialState()` reproduces the live state. */
export function reduceEvent(state: InvestigationViewState, ev: InvestigationEvent): InvestigationViewState {
  let s: InvestigationViewState = { ...state, lastSeq: Math.max(state.lastSeq, typeof ev.seq === "number" ? ev.seq : 0) };
  const pid = typeof ev.paper_id === "string" ? ev.paper_id : null;
  const at = { seq: ev.seq ?? 0, ts: ev.ts ?? null };
  switch (ev.type) {
    case "investigation.created":
      return { ...s, id: str(ev.run_id, str(ev.investigation, s.id ?? "")) || s.id, status: s.status === "draft" ? "draft" : s.status };
    case "document.uploaded": {
      const f = ev.file as UploadedFile | undefined;
      if (!f) return s;
      s = { ...s, files: [...s.files.filter((x) => x.file_id !== f.file_id), f] };
      return pushFeed(s, { ...at, kind: f.status === "accepted" ? "milestone" : "error",
        text: f.status === "accepted" ? `Received ${f.name}${f.detail ? ` (${f.detail})` : ""}.` : `${f.name} needs attention: ${f.detail || f.status}.` });
    }
    case "voice.transcribed":
      return pushFeed({ ...s, transcript: str(ev.text) || s.transcript }, { ...at, kind: "milestone", text: "Transcription complete." });
    case "investigation.started":
      return pushFeed({ ...s, status: "running", announced: true }, { ...at, kind: "milestone", text: "The investigation started." });
    case "document.parsing.started":
      return pushFeed(s, { ...at, kind: "milestone", agent: "research", paper_id: pid ?? undefined, text: `Parsing ${pid ?? "the document"}…` });
    case "investigation.intent": {
      s = {
        ...s, status: "running", announced: true,
        intent: {
          instruction: str(ev.instruction), source: str(ev.source, "default"), depth: str(ev.depth, "standard"), focus: strs(ev.focus),
          skip: strs(ev.skip), clarification: (ev.clarification as string | null) ?? null, interpreted_by: str(ev.interpreted_by, "default"),
        },
      };
      for (const id of strs(ev.papers)) s = withPaper(s, id, (p) => p);
      return s;
    }
    case "paper.started":
      return pid ? withPaper({ ...s, status: "running", announced: true }, pid, (p) => p) : s;
    case "document.parsed":
      s = pid ? withPaper(s, pid, (p) => ({
        ...p, parsed: { units: num(ev.units) ?? 0, pages: num(ev.pages) ?? 0, warnings: num(ev.warnings) ?? 0, quality: str(ev.quality, "full"), limitations: strs(ev.limitations) },
      })) : s;
      return pushFeed(s, { ...at, kind: "milestone", paper_id: pid ?? undefined, agent: "research",
        text: `Parsed ${pid}: ${num(ev.units) ?? 0} text units on ${num(ev.pages) ?? 0} pages${ev.quality === "partial" ? ", with limitations" : ""}.` });
    case "claim.extracted":
      return pid ? withPaper(s, pid, (p) => ({
        ...p, claims: [...p.claims.filter((c) => c.claim_id !== ev.claim_id),
          { claim_id: str(ev.claim_id), text: str(ev.text), kind: str(ev.kind), quantitative: ev.quantitative === true, evidence_edges: null }],
      })) : s;
    case "evidence.mapped":
      return pid ? withPaper(s, pid, (p) => ({
        ...p, claims: p.claims.map((c) => (c.claim_id === ev.claim_id ? { ...c, evidence_edges: num(ev.edges) } : c)),
      })) : s;
    case "investigation.plan.created": {
      const tasks = (Array.isArray(ev.tasks) ? ev.tasks : []) as PlannedTaskState[];
      s = pid ? withPaper(s, pid, (p) => ({ ...p, plan: tasks.filter((t) => isAgent(t.agent)) })) : s;
      for (const t of tasks) {
        if (!pid || !isAgent(t.agent)) continue;
        const id = `${pid}:${t.key}`;
        if (s.tasks[id]) continue;
        const status: TaskStatus = t.action === "run" ? "queued" : t.action === "blocked" ? "blocked" : "not_applicable";
        s = upsertTask(s, { type: "plan", task_id: id, paper_id: pid, agent: t.agent, key: t.key }, { status, reason: t.reason ?? null });
      }
      const run = tasks.filter((t) => t.action === "run").length;
      return pushFeed(s, { ...at, kind: "milestone", agent: "lead_investigator", paper_id: pid ?? undefined,
        text: `Lead Investigator planned the review of ${pid}: ${run} of ${tasks.length} verification steps will run${tasks.length - run ? `, ${tasks.length - run} will not` : ""}.` });
    }
    case "phase.investigation.started": case "phase.verification.started": case "phase.dossier.started":
    case "phase.investigation.completed": case "phase.verification.completed": case "phase.dossier.completed": {
      const [, phase, kind] = ev.type.split(".") as [string, PhaseKey, "started" | "completed"];
      s = pid ? withPaper(s, pid, (p) => ({ ...p, phases: { ...p.phases, [phase]: kind === "started" ? "running" : "done" } })) : s;
      if (kind === "started" && pid) {
        const label = PHASES.find((p) => p.key === phase)?.label ?? phase;
        s = pushFeed(s, { ...at, kind: "milestone", paper_id: pid, text: `${label} started for ${pid}.` });
      }
      return s;
    }
    case "agent.started":
      return upsertTask({ ...s, status: "running", announced: true }, ev, { status: "working", reason: null });
    case "agent.completed": {
      const outputs = (ev.outputs && typeof ev.outputs === "object" ? ev.outputs : {}) as Record<string, unknown>;
      s = upsertTask(s, ev, { status: (str(ev.status, "completed") as TaskStatus), outputs, seconds: num(ev.seconds) });
      return pushFeed(s, { ...at, kind: "agent", agent: isAgent(ev.agent) ? ev.agent : undefined, paper_id: pid ?? undefined,
        text: `${agentName(ev.agent)} finished "${str(ev.title)}" for ${pid}${summarize(outputs)}.` });
    }
    case "agent.failed": {
      const errors = strs(ev.errors);
      s = upsertTask(s, ev, { status: "failed", errors, reason: (ev.reason as string | null) ?? null, seconds: num(ev.seconds) });
      return pushFeed(s, { ...at, kind: "error", agent: isAgent(ev.agent) ? ev.agent : undefined, paper_id: pid ?? undefined,
        text: `${agentName(ev.agent)} could not finish "${str(ev.title)}" for ${pid}${errors[0] ? `: ${errors[0]}` : ""}.` });
    }
    case "agent.skipped": {
      s = upsertTask(s, ev, { status: (str(ev.status, "not_applicable") as TaskStatus), reason: (ev.reason as string | null) ?? null });
      return pushFeed(s, { ...at, kind: "agent", agent: isAgent(ev.agent) ? ev.agent : undefined, paper_id: pid ?? undefined,
        text: `${agentName(ev.agent)} did not run "${str(ev.title)}" for ${pid}: ${str(ev.reason, "not applicable")}.` });
    }
    case "finding.detected": {
      const id = `${pid}:${str(ev.ref)}`;
      if (!pid || !ev.ref) return s;
      const f: FindingState = {
        ref: str(ev.ref), paper_id: pid, stage: "needs_verification", finding_id: null, title: str(ev.title), statement: str(ev.statement),
        severity: str(ev.severity, "info"), class_: str(ev.class_), claim_ids: strs(ev.claim_ids), locators: strs(ev.locators),
        agent: isAgent(ev.agent) ? ev.agent : null, contributors: [], disposition: null, reasons: [], checks: [], confidence: null,
        detected_seq: ev.seq ?? 0, settled_seq: null,
      };
      s = { ...s, findings: { ...s.findings, [id]: s.findings[id] ?? f }, findingOrder: s.findings[id] ? s.findingOrder : [...s.findingOrder, id] };
      return pushFeed(s, { ...at, kind: "finding", agent: f.agent ?? undefined, paper_id: pid, ref: f.ref,
        text: `Finding needs verification: ${f.title} (${pid}).` });
    }
    case "finding.verified": case "finding.revised": case "finding.rejected": {
      const stage: FindingStage = ev.type === "finding.verified" ? "verified" : ev.type === "finding.revised" ? "revised" : "rejected";
      s = settleFinding(s, ev, stage);
      const verb = stage === "verified" ? "verified" : stage === "revised" ? `kept with a lower standing (${str(ev.disposition)})` : "rejected";
      const reason = strs(ev.reasons)[0];
      return pushFeed(s, { ...at, kind: "finding", agent: "evidence_guardian", paper_id: pid ?? undefined, ref: str(ev.ref),
        text: `Evidence Guardian ${verb}: ${str(ev.title, "a finding")}${reason && stage !== "verified" ? `: ${reason}` : ""}.` });
    }
    case "dossier.generated":
      s = pid ? withPaper(s, pid, (p) => ({
        ...p, outcome: { recommendation: str(ev.recommendation), confidence: str(ev.confidence), verified_findings: num(ev.verified_findings) ?? 0, discrepancies: num(ev.discrepancies) ?? 0 },
      })) : s;
      return pushFeed(s, { ...at, kind: "milestone", agent: "dossier_writer", paper_id: pid ?? undefined,
        text: `Dossier ready for ${pid}: ${str(ev.recommendation)}.` });
    case "paper.finished":
      return pid ? withPaper(s, pid, (p) => ({ ...p, finished: true })) : s;
    case "collection.started":
      return pushFeed({ ...s, collection: "running" }, { ...at, kind: "milestone", text: "Comparing the papers across the collection." });
    case "collection.completed":
      return pushFeed({ ...s, collection: "done" }, { ...at, kind: "milestone", text: "Collection summary ready." });
    case "investigation.completed":
      return pushFeed({ ...s, status: "done" }, { ...at, kind: "milestone", text: "The investigation is complete." });
    case "investigation.failed":
      return pushFeed({ ...s, status: "failed", error: str(ev.error, "The investigation failed.") }, { ...at, kind: "error", text: "The investigation failed." });
    case "investigation.interrupted":
      return pushFeed({ ...s, status: "interrupted", error: str(ev.reason) || null }, { ...at, kind: "error", text: `The investigation was interrupted: ${str(ev.reason, "the server restarted")}.` });
    case "agent.spawned": {
      const agent = str(ev.agent), instance = str(ev.instance);
      if (!pid || !agent || !instance) return s;
      s = withFleet(s, pid, agent, instance, (i) => ({ task: str(ev.task, i.task), agent, instance, status: "working", steps: [] }));
      return pushFeed(s, { ...at, kind: "agent", paper_id: pid, text: `${fleetKindName(agent)} ${instance} started${str(ev.task) ? `: ${str(ev.task)}` : ""}`,
        fleet: { kind: "spawned", agent, instance } });
    }
    case "agent.step": {
      const agent = str(ev.agent), instance = str(ev.instance), n = num(ev.step);
      if (!pid || !agent || !instance || n === null) return s;
      return withFleet(s, pid, agent, instance, (i) => (i.steps.some((x) => x.n === n) ? i
        : { ...i, steps: [...i.steps, { n, action: str(ev.action), detail: str(ev.detail) }].sort((a, b) => a.n - b.n) }));
    }
    case "agent.finished": {
      const agent = str(ev.agent), instance = str(ev.instance);
      if (!pid || !agent || !instance) return s;
      const outcome = str(ev.outcome), summary = str(ev.summary);
      s = withFleet(s, pid, agent, instance, (i) => ({ ...i, status: outcome === "failed" ? "failed" : "done", outcome, summary }));
      return pushFeed(s, { ...at, kind: outcome === "failed" ? "error" : "agent", paper_id: pid,
        text: `${fleetKindName(agent)} ${instance} finished: ${outcome || "done"}${summary ? ` (${summary})` : ""}`,
        fleet: { kind: "finished", agent, instance, outcome } });
    }
    case "plan.revised": {
      if (!pid) return s;
      const reason = str(ev.reason), action = str(ev.action);
      s = withPaper(s, pid, (p) => ({ ...p, revisions: [...p.revisions, { reason, action }] }));
      return pushFeed(s, { ...at, kind: "agent", agent: "lead_investigator", paper_id: pid, text: `Re-planned: ${reason} → ${action}`,
        fleet: { kind: "revised" } });
    }
    default:
      return s;
  }
}

export const foldEvents = (events: InvestigationEvent[], from = initialState()): InvestigationViewState => events.reduce(reduceEvent, from);

// ---- derived views ------------------------------------------------------------------------------------------------

export function currentPhase(s: InvestigationViewState): Phase {
  if (s.status === "done") return "complete";
  if (!s.announced) return "idle";
  const open = s.paperOrder.map((id) => s.papers[id]).filter((p) => !p.finished);
  if (open.length === 0) return s.paperOrder.length ? "dossier" : "investigation";
  let lowest = 2;
  for (const p of open) {
    const idx = p.phases.investigation !== "done" ? 0 : p.phases.verification !== "done" ? 1 : 2;
    lowest = Math.min(lowest, idx);
  }
  return PHASES[lowest].key;
}

const FINAL: TaskStatus[] = ["completed", "partial", "failed", "blocked", "not_applicable", "needs_review"];

export function agentStatus(s: InvestigationViewState, agent: AgentKey): AgentStatus {
  const tasks = Object.values(s.tasks).filter((t) => t.agent === agent);
  if (tasks.length === 0) return "idle";
  if (tasks.some((t) => t.status === "working")) return "working";
  if (tasks.some((t) => t.status === "failed")) return "failed";
  if (tasks.every((t) => FINAL.includes(t.status))) {
    if (tasks.every((t) => t.status === "not_applicable")) return "not_applicable";
    if (tasks.every((t) => t.status === "blocked" || t.status === "not_applicable")) return "blocked";
    if (tasks.some((t) => t.status === "needs_review")) return "needs_review";
    return "completed";
  }
  return tasks.some((t) => FINAL.includes(t.status) && t.status !== "not_applicable" && t.status !== "blocked") ? "waiting" : "queued";
}

export function sphereState(s: InvestigationViewState, ui: { listening?: boolean } = {}): SphereState {
  if (ui.listening) return "listening";
  if (s.status === "failed" || s.status === "interrupted") return "error";
  if (s.status === "done") return "complete";
  if (!s.announced) return "idle";
  const tasks = Object.values(s.tasks);
  if (tasks.some((t) => t.status === "working" && t.phase !== "investigation")) return "investigating";
  const planned = s.paperOrder.some((id) => s.papers[id].plan !== null);
  const verificationBegun = tasks.some((t) => t.phase !== "investigation" && ["working", "completed", "partial", "failed"].includes(t.status));
  if (planned && !verificationBegun) return "deploying";
  return "thinking"; // phase 1 work, or a pause between phases
}

export const findingsList = (s: InvestigationViewState): FindingState[] => s.findingOrder.map((id) => s.findings[id]);

export function mergeSnapshot(s: InvestigationViewState, snap: { investigation_id: string; status: string; files?: UploadedFile[]; error?: string | null }): InvestigationViewState {
  const files = snap.files && snap.files.length ? snap.files : s.files;
  return { ...s, id: snap.investigation_id, status: snap.status as InvestigationStatus, files, error: snap.error ?? s.error };
}
