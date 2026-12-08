/**
 * Presentation helpers for the live workspace. Everything here is a pure function of the reducer state (or of an API
 * answer): status wording, scoping by paper, activity line, dependency derivation, link building. No React, no timers.
 */
import {
  AGENTS, AGENT_ORDER, PHASES, agentStatus, currentPhase,
  type AgentKey, type AgentStatus, type FeedItem, type FindingState, type InvestigationViewState, type IntentState,
  type PhaseKey, type TaskState, type TaskStatus,
} from "@/state/investigation";

export type Tone = "neutral" | "ok" | "warn" | "bad" | "info";
/** Icon names are resolved to lucide components in `icons.tsx`; the names keep this module free of React. */
export type IconName =
  | "dashed" | "clock" | "spinner" | "hourglass" | "check" | "eye" | "x" | "ban" | "minus" | "shield-check" | "pencil" | "arrow-down"
  | "flag" | "sparkles" | "alert";

export interface StatusView { label: string; tone: Tone; icon: IconName }

export const AGENT_STATUS_VIEW: Record<AgentStatus, StatusView> = {
  idle: { label: "Idle", tone: "neutral", icon: "dashed" },
  queued: { label: "Queued", tone: "neutral", icon: "clock" },
  working: { label: "Working", tone: "info", icon: "spinner" },
  waiting: { label: "Waiting", tone: "neutral", icon: "hourglass" },
  completed: { label: "Completed", tone: "ok", icon: "check" },
  needs_review: { label: "Needs review", tone: "warn", icon: "eye" },
  failed: { label: "Failed", tone: "bad", icon: "x" },
  blocked: { label: "Blocked", tone: "warn", icon: "ban" },
  not_applicable: { label: "Not applicable", tone: "neutral", icon: "minus" },
};

export const TASK_STATUS_VIEW: Record<TaskStatus, StatusView> = {
  queued: AGENT_STATUS_VIEW.queued,
  working: AGENT_STATUS_VIEW.working,
  completed: AGENT_STATUS_VIEW.completed,
  partial: { label: "Completed with limitations", tone: "warn", icon: "check" },
  failed: AGENT_STATUS_VIEW.failed,
  blocked: AGENT_STATUS_VIEW.blocked,
  not_applicable: AGENT_STATUS_VIEW.not_applicable,
  needs_review: AGENT_STATUS_VIEW.needs_review,
};

export const taskStatusView = (s: string): StatusView =>
  TASK_STATUS_VIEW[s as TaskStatus] ?? { label: s.replace(/_/g, " ") || "Unknown", tone: "neutral", icon: "dashed" };

/** A failed or interrupted run no longer works on anything: a task last seen "working" is shown as stopped, not as live. */
export const STOPPED_VIEW: StatusView = { label: "Stopped before finishing", tone: "warn", icon: "alert" };
export const runStopped = (s: Pick<InvestigationViewState, "status">): boolean => s.status === "failed" || s.status === "interrupted";

export function taskViewIn(state: Pick<InvestigationViewState, "status">, task: Pick<TaskState, "status">): StatusView {
  return task.status === "working" && runStopped(state) ? STOPPED_VIEW : taskStatusView(task.status);
}

// ---- phases ------------------------------------------------------------------------------------------------------

export type PhaseStepStatus = "pending" | "active" | "done" | "stopped";
export interface PhaseStep { key: PhaseKey; label: string; description: string; status: PhaseStepStatus }

const PHASE_TEXT: Record<PhaseKey, string> = {
  investigation: "Reads the paper, extracts the central claims and plans the review.",
  verification: "Specialist auditors check the claims; the Evidence Guardian challenges every finding.",
  dossier: "Writes the dossier from the findings that were validated.",
};

export const PHASE_STATUS_VIEW: Record<PhaseStepStatus, StatusView> = {
  pending: { label: "Pending", tone: "neutral", icon: "dashed" },
  active: { label: "Active", tone: "info", icon: "spinner" },
  done: { label: "Done", tone: "ok", icon: "check" },
  stopped: { label: "Stopped", tone: "bad", icon: "alert" },
};

/** The three phases with their state, derived from `currentPhase` only. */
export function phaseSteps(state: InvestigationViewState): PhaseStep[] {
  const cur = currentPhase(state);
  const stopped = state.status === "failed" || state.status === "interrupted";
  const idx = PHASES.findIndex((p) => p.key === cur);
  return PHASES.map((p, i) => {
    let status: PhaseStepStatus;
    if (cur === "complete") status = "done";
    else if (cur === "idle") status = "pending";
    else status = i < idx ? "done" : i === idx ? (stopped ? "stopped" : "active") : "pending";
    return { key: p.key, label: p.label, description: PHASE_TEXT[p.key], status };
  });
}

// ---- scoping by paper --------------------------------------------------------------------------------------------

/** The state restricted to one paper. Feed items that belong to no paper (completion, errors, collection) stay. */
export function scopeState(state: InvestigationViewState, paperId: string | null): InvestigationViewState {
  if (!paperId) return state;
  const only = <T extends { paper_id: string }>(r: Record<string, T>) =>
    Object.fromEntries(Object.entries(r).filter(([, v]) => v.paper_id === paperId));
  return {
    ...state,
    papers: state.papers[paperId] ? { [paperId]: state.papers[paperId] } : {},
    paperOrder: state.paperOrder.filter((p) => p === paperId),
    tasks: only(state.tasks),
    findings: only(state.findings),
    findingOrder: state.findingOrder.filter((id) => state.findings[id]?.paper_id === paperId),
    feed: filterFeed(state.feed, paperId),
  };
}

export const filterFeed = (feed: FeedItem[], paperId: string | null): FeedItem[] =>
  paperId ? feed.filter((f) => !f.paper_id || f.paper_id === paperId) : feed;

/** Feed newest first. */
export const feedNewestFirst = (feed: FeedItem[]): FeedItem[] => [...feed].reverse();

export const FEED_KIND_VIEW: Record<FeedItem["kind"], StatusView> = {
  milestone: { label: "Milestone", tone: "info", icon: "flag" },
  agent: { label: "Agent", tone: "neutral", icon: "sparkles" },
  finding: { label: "Finding", tone: "warn", icon: "eye" },
  error: { label: "Error", tone: "bad", icon: "alert" },
};

/** The latest real event, shown under the sphere. Null before anything has happened. */
export const activityLine = (state: InvestigationViewState): FeedItem | null => state.feed[state.feed.length - 1] ?? null;

// ---- agents ------------------------------------------------------------------------------------------------------

export const tasksOfAgent = (state: InvestigationViewState, agent: AgentKey): TaskState[] =>
  Object.values(state.tasks).filter((t) => t.agent === agent);

const OUTPUT_LABELS: [string, string][] = [
  ["claims", "claims"], ["units", "text units"], ["checks", "checks"], ["passed", "passed"], ["failed", "failed"],
  ["findings", "findings"], ["verified", "verified"], ["candidates", "candidate findings"], ["questions", "author questions"],
  ["kept", "kept"], ["dropped", "dropped"], ["targets", "targets"],
];

/** "6 claims, 2 verified" from a task's numeric outputs; empty when it reported none of the known counts. */
export function outputSummary(outputs: Record<string, unknown>): string {
  const parts: string[] = [];
  for (const [k, label] of OUTPUT_LABELS) {
    const v = outputs[k];
    if (typeof v === "number") parts.push(`${v} ${label}`);
  }
  return parts.join(", ");
}

/** What the agent is doing now: its working task, else the next queued one, else the last it finished. */
export function agentHeadline(state: InvestigationViewState, agent: AgentKey): string | null {
  const tasks = tasksOfAgent(state, agent);
  if (tasks.length === 0) return null;
  const multi = state.paperOrder.length > 1;
  const label = (t: TaskState) => (multi && t.paper_id ? `${t.title} (${t.paper_id})` : t.title);
  const working = tasks.filter((t) => t.status === "working");
  if (working.length) return working.map(label).join("; ");
  const queued = tasks.find((t) => t.status === "queued");
  if (queued) return label(queued);
  return label(tasks[tasks.length - 1]);
}

/** The agent's latest meaningful output: the summary of the last task that reported one. */
export function agentLatestOutput(state: InvestigationViewState, agent: AgentKey): string | null {
  const tasks = tasksOfAgent(state, agent);
  const findings = Object.values(state.findings).filter((f) => f.agent === agent).length;
  for (let i = tasks.length - 1; i >= 0; i--) {
    const t = tasks[i];
    if (t.status === "working" || t.status === "queued") continue;
    const s = outputSummary(t.outputs);
    if (s) return s;
  }
  if (findings) return `${findings} finding${findings === 1 ? "" : "s"} proposed`;
  return null;
}

/** Why the agent did not run (blocked or not applicable), from the reason the plan or the task gave. */
export function agentReason(state: InvestigationViewState, agent: AgentKey): string | null {
  const t = [...tasksOfAgent(state, agent)].reverse().find((x) => (x.status === "blocked" || x.status === "not_applicable") && x.reason);
  return t?.reason ?? null;
}

export interface AgentCardView {
  agent: AgentKey;
  name: string;
  responsibility: string;
  accent: string;
  status: AgentStatus;
  view: StatusView;
  /** The agent was working when the run failed or was interrupted; nothing is running now. */
  stopped: boolean;
  headline: string | null;
  output: string | null;
  reason: string | null;
  taskCount: number;
}

export function agentCards(state: InvestigationViewState): AgentCardView[] {
  return AGENT_ORDER.map((agent) => {
    const status = agentStatus(state, agent);
    const stopped = status === "working" && runStopped(state);
    return {
      agent, name: AGENTS[agent].name, responsibility: AGENTS[agent].responsibility, accent: AGENTS[agent].accent,
      status, stopped, view: stopped ? STOPPED_VIEW : AGENT_STATUS_VIEW[status], headline: agentHeadline(state, agent), output: agentLatestOutput(state, agent), reason: agentReason(state, agent),
      taskCount: tasksOfAgent(state, agent).length,
    };
  });
}

// ---- dependencies (derived from task keys; the backend reports none) ---------------------------------------------

const DEPENDS_ON: Record<string, string[]> = {
  ingest: [],
  claims: ["ingest"],
  plan: ["ingest", "claims"],
  stat: ["ingest", "claims"],
  data: ["ingest", "claims"],
  code: ["ingest", "claims"],
  method: ["ingest", "claims"],
  evidence: ["ingest", "claims"],
  guardian: ["stat", "data", "code", "method", "evidence"],
  writers: ["guardian"],
};

export interface DependencyView { key: string; title: string; agent: AgentKey | null; status: StatusView | null }

/** The tasks this task waits for, with their current state in the same paper. Unknown keys have no dependencies. */
export function taskDependencies(state: InvestigationViewState, task: TaskState): DependencyView[] {
  return (DEPENDS_ON[task.key] ?? []).map((key) => {
    const t = state.tasks[`${task.paper_id}:${key}`];
    return { key, title: t?.title ?? key, agent: t?.agent ?? null, status: t ? taskStatusView(t.status) : null };
  });
}

export function formatSeconds(s: number | null): string | null {
  if (s === null || !Number.isFinite(s)) return null;
  if (s < 1) return "under 1 s";
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)} s`;
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
}

/** Outputs of a task as readable rows: `not_run: 2` becomes `Not run` / `2`. Nested values are shown as compact JSON. */
export function outputRows(outputs: Record<string, unknown>): { label: string; value: string }[] {
  return Object.entries(outputs).map(([k, v]) => {
    const label = k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
    const value = v === null || v === undefined ? "none" : typeof v === "object" ? JSON.stringify(v) : String(v);
    return { label, value };
  });
}

// ---- findings ----------------------------------------------------------------------------------------------------

export interface FindingStageView extends StatusView { settled: boolean; muted: boolean }

/** The verification stage of a finding: provisional until the Evidence Guardian settles it. */
export function findingStageView(f: Pick<FindingState, "stage" | "disposition">): FindingStageView {
  switch (f.stage) {
    case "needs_verification":
      return { label: "Needs verification", tone: "warn", icon: "hourglass", settled: false, muted: false };
    case "verified":
      return { label: "Verified", tone: "ok", icon: "shield-check", settled: true, muted: false };
    case "revised":
      return f.disposition === "downgraded"
        ? { label: "Downgraded", tone: "warn", icon: "arrow-down", settled: true, muted: false }
        : { label: "Revised", tone: "info", icon: "pencil", settled: true, muted: false };
    case "rejected":
      return { label: "Rejected", tone: "neutral", icon: "ban", settled: true, muted: true };
  }
}

const SEVERITY_TONE: Record<string, Tone> = { critical: "bad", high: "bad", medium: "warn", low: "info", info: "neutral" };
export const severityTone = (s: string): Tone => SEVERITY_TONE[s] ?? "neutral";
export const severityLabel = (s: string): string => (s ? s[0].toUpperCase() + s.slice(1) : "Info");

/** Findings of the state, newest-detected first, optionally limited to one paper. */
export function visibleFindings(state: InvestigationViewState, paperId: string | null): FindingState[] {
  return state.findingOrder
    .map((id) => state.findings[id])
    .filter((f) => !paperId || f.paper_id === paperId)
    .reverse();
}

export const findingKey = (f: Pick<FindingState, "paper_id" | "ref">) => `${f.paper_id}:${f.ref}`;

// ---- links into the existing audit screens -----------------------------------------------------------------------

/** The legacy paper screen. A locator or finding id is passed the way that screen reads it (`?locator=`, `?finding=`). */
export function auditLink(runId: string, paperId: string, opts: { locator?: string | null; findingId?: string | null } = {}): string {
  const sp = new URLSearchParams();
  if (opts.findingId) sp.set("finding", opts.findingId);
  if (opts.locator) sp.set("locator", opts.locator);
  const q = sp.toString();
  return `/run/${encodeURIComponent(runId)}/paper/${encodeURIComponent(paperId)}${q ? `?${q}` : ""}`;
}

/** The paper a canonical locator (`P01/paper.pdf#p1/...`) belongs to, when it is one of the known papers. */
export function locatorPaper(locator: string, knownPapers: string[], fallback: string | null): string | null {
  const head = locator.split("/")[0];
  return knownPapers.includes(head) ? head : fallback;
}

/** A short chip label for a locator: the file name and the part after `#` (`analysis.py L9-9`), else just the file name. */
export function locatorLabel(locator: string): string {
  const [file, rest] = locator.split("#");
  const name = file.split("/").pop() || locator;
  return rest ? `${name} ${rest}` : name;
}

/** `F-001` out of `P01:F-001` (Ask the Auditor names findings with the paper id in front). */
export function splitRecordId(id: string): { paperId: string | null; findingId: string } {
  const i = id.indexOf(":");
  return i < 0 ? { paperId: null, findingId: id } : { paperId: id.slice(0, i), findingId: id.slice(i + 1) };
}

// ---- ask the auditor ---------------------------------------------------------------------------------------------

/** Spec 10.3 example questions; the finding-specific ones are offered only once there is a finding to ask about. */
export function exampleQuestions(state: Pick<InvestigationViewState, "findingOrder">): string[] {
  const hasFindings = state.findingOrder.length > 0;
  return [
    ...(hasFindings ? ["Why did you flag the first finding?"] : []),
    "Did you actually reproduce the main result?",
    ...(hasFindings ? ["Which findings are still uncertain?"] : []),
    "What would the authors need to clarify?",
    "Which steps were skipped?",
  ];
}

export const answerModeLabel = (mode: string): string =>
  mode === "model" ? "Written from the stored records by the model" : "Assembled from the stored records";

export const NO_ANSWER_NOTE =
  "The stored review does not contain enough to answer this. That describes what was recorded, not the paper itself.";

export function shareLink(href: string, token: string): string {
  const u = new URL(href);
  u.search = "";
  u.hash = "";
  u.searchParams.set("share", token);
  return u.toString();
}

// ---- scope / intent ----------------------------------------------------------------------------------------------

export const interpretedByKeywords = (intent: IntentState): boolean => intent.interpreted_by !== "model";

export function scopeRows(intent: IntentState): { label: string; value: string }[] {
  return [
    { label: "Request", value: intent.instruction || "(no instruction given: default review)" },
    { label: "Depth", value: intent.depth },
    { label: "Focus", value: intent.focus.length ? intent.focus.join(", ") : "all areas" },
    { label: "Skipped steps", value: intent.skip.length ? intent.skip.join(", ") : "none" },
    { label: "Interpreted by", value: interpretedByKeywords(intent) ? "keyword rules (no model was used)" : "the model" },
  ];
}

// ---- claims ------------------------------------------------------------------------------------------------------

export interface ClaimsGroup {
  paperId: string;
  claims: InvestigationViewState["papers"][string]["claims"];
  parsed: InvestigationViewState["papers"][string]["parsed"];
}

export function claimGroups(state: InvestigationViewState, paperId: string | null): ClaimsGroup[] {
  return state.paperOrder
    .filter((id) => !paperId || id === paperId)
    .map((id) => ({ paperId: id, claims: state.papers[id].claims, parsed: state.papers[id].parsed }));
}

/** "3 evidence links", "no evidence found", or "not mapped yet" (the Research Agent has not reached this claim). */
export function evidenceLabel(edges: number | null): string {
  if (edges === null) return "evidence not mapped yet";
  if (edges === 0) return "no evidence links found";
  return `${edges} evidence link${edges === 1 ? "" : "s"}`;
}

// ---- the state of the whole page ---------------------------------------------------------------------------------

/** The first sentence of a statement (for the collapsed card); the whole text when it has no clear sentence end. */
export function firstSentence(text: string): string {
  const t = text.trim().replace(/\s+/g, " ");
  const m = /^(.+?[.!?])(\s|$)/.exec(t);
  return m ? m[1] : t;
}

/** "14:03:22" for an event timestamp in epoch seconds; empty when the event carried none. */
export function clockTime(ts: number | null): string {
  if (ts === null || !Number.isFinite(ts)) return "";
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** A contributor or proposer named by the backend: an agent key becomes the agent's name, anything else stays as sent. */
export const agentLabel = (v: string): string => (v in AGENTS ? AGENTS[v as AgentKey].name : v.replace(/_/g, " "));

export const INVESTIGATION_STATUS_VIEW: Record<InvestigationViewState["status"], StatusView> = {
  draft: { label: "Draft, not started", tone: "neutral", icon: "dashed" },
  queued: { label: "Queued", tone: "neutral", icon: "clock" },
  running: { label: "Running", tone: "info", icon: "spinner" },
  interrupted: { label: "Interrupted", tone: "warn", icon: "alert" },
  done: { label: "Complete", tone: "ok", icon: "check" },
  failed: { label: "Failed", tone: "bad", icon: "x" },
};

/** What to tell the user while the stored record has no events (yet). Null once there is something to show. */
export function emptyStateKind(s: InvestigationViewState): "draft" | "queued" | "starting" | "legacy" | null {
  if (s.announced || s.feed.length > 0 || s.paperOrder.length > 0) return null;
  switch (s.status) {
    case "draft": return "draft";
    case "queued": return "queued";
    case "running": return "starting";
    case "done": return "legacy"; // finished before live events were recorded
    default: return null;
  }
}
