/**
 * What the Research Team column and the Live Activity path show. Everything is derived from the investigation state
 * (the persisted events) or, on the landing screen, from the user's own actions: nothing here invents progress.
 */
import {
  AGENT_ORDER, AGENTS, currentPhase, fleetKindName, type AgentKey, type FleetInstance, type InvestigationViewState, type PlanRevision, type TaskState,
} from "@/state/investigation";

// ---- the team ---------------------------------------------------------------------------------------------------

/** Two or three words for a task that is running now. */
const WORKING: Record<string, string> = {
  ingest: "Parsing documents...", claims: "Extracting key claims...", plan: "Planning the review...", stat: "Checking statistics...",
  data: "Analyzing datasets...", code: "Reviewing code...", method: "Auditing methodology...", evidence: "Mapping evidence...",
  guardian: "Challenging findings...", writers: "Writing the dossier...",
};
/** The same step once it has finished. */
const DONE: Record<string, string> = {
  ingest: "Documents parsed", claims: "Key claims extracted", plan: "Review planned", stat: "Statistics checked",
  data: "Datasets analyzed", code: "Code reviewed", method: "Methodology audited", evidence: "Evidence mapped",
  guardian: "Findings validated", writers: "Dossier written",
};
const STEP_ORDER = ["ingest", "claims", "plan", "stat", "data", "code", "method", "evidence", "guardian", "writers"];
const STARTED: TaskState["status"][] = ["working", "completed", "partial", "failed", "needs_review"];
const FINISHED: TaskState["status"][] = ["completed", "partial", "failed", "blocked", "not_applicable", "needs_review"];

export type MemberState = "working" | "waiting" | "done" | "failed" | "stopped";
export interface TeamMember { agent: AgentKey; name: string; accent: string; action: string; state: MemberState }

const tasksOf = (s: InvestigationViewState, agent: AgentKey) => Object.values(s.tasks).filter((t) => t.agent === agent);
const stopped = (s: Pick<InvestigationViewState, "status">) => s.status === "failed" || s.status === "interrupted";

/** Agents that have started work, in the team's fixed order, each with what it is doing in a few words. */
export function teamMembers(s: InvestigationViewState): TeamMember[] {
  const out: TeamMember[] = [];
  for (const agent of AGENT_ORDER) {
    const tasks = tasksOf(s, agent);
    if (!tasks.some((t) => STARTED.includes(t.status))) continue;
    const working = tasks.find((t) => t.status === "working");
    let state: MemberState;
    let action: string;
    if (working) {
      state = stopped(s) ? "stopped" : "working";
      action = state === "stopped" ? "Stopped" : WORKING[working.key] ?? "Working...";
    } else if (tasks.some((t) => t.status === "failed")) {
      state = "failed";
      action = "Could not finish";
    } else if (tasks.some((t) => t.status === "queued") && !stopped(s)) {
      state = "waiting";
      action = "Waiting...";
    } else {
      state = "done";
      const last = [...tasks].reverse().find((t) => t.status === "completed" || t.status === "partial");
      action = last ? DONE[last.key] ?? "Finished" : "Finished";
    }
    out.push({ agent, name: AGENTS[agent].name, accent: AGENTS[agent].accent, action, state });
  }
  return out;
}

/** Agents the plan did not use, each with the reason; shown beneath the team so an absent agent is explained. */
export function unusedAgents(s: InvestigationViewState): { agent: AgentKey; name: string; reason: string }[] {
  if (!s.paperOrder.some((id) => s.papers[id].plan !== null)) return [];
  const used = new Set(teamMembers(s).map((m) => m.agent));
  const out: { agent: AgentKey; name: string; reason: string }[] = [];
  for (const agent of AGENT_ORDER) {
    if (used.has(agent)) continue;
    const t = tasksOf(s, agent).find((x) => (x.status === "blocked" || x.status === "not_applicable") && x.reason);
    if (t?.reason) out.push({ agent, name: AGENTS[agent].name, reason: t.reason });
  }
  return out;
}

// ---- the fleet --------------------------------------------------------------------------------------------------

export interface FleetRow { key: string; label: string; status: FleetInstance["status"]; action: string; outcome: string | null; summary: string | null }
export interface FleetGroup {
  agent: string; title: string; header: string; rows: FleetRow[];
  /** Finished instances left out of `rows` so a long list stays readable; shown as "N finished". */
  collapsed: number;
}
export const COLLAPSE_AFTER = 8;
const GROUP_TITLE: Record<string, string> = { investigator: "Claim investigators", skeptic: "Skeptics" };
const GROUP_NOUN: Record<string, [string, string]> = { investigator: ["investigator", "investigators"], skeptic: ["skeptic", "skeptics"] };
const GROUP_ORDER = ["investigator", "skeptic"];
const FLEET_STEPS = 12;

/** What an instance is doing, from its latest step. */
export function fleetAction(i: FleetInstance): string {
  const last = i.steps[i.steps.length - 1];
  if (!last) return i.status === "working" ? "starting" : "no steps";
  switch (last.action) {
    case "search": return `searching "${last.detail}"`;
    case "read": return `reading ${last.detail}`;
    case "checks": return "checking the recomputations";
    case "finish": return "finishing";
    default: return last.detail || last.action;
  }
}

/** The fleets of the papers in `s`, grouped by kind (investigators, then skeptics, then any other kind). */
export function fleetGroups(s: InvestigationViewState): FleetGroup[] {
  const all = s.paperOrder.flatMap((id) => s.papers[id]?.fleet ?? []);
  const kinds = [...new Set(all.map((i) => i.agent))].sort((a, b) => {
    const x = GROUP_ORDER.indexOf(a), y = GROUP_ORDER.indexOf(b);
    return (x < 0 ? GROUP_ORDER.length : x) - (y < 0 ? GROUP_ORDER.length : y);
  });
  return kinds.map((agent) => {
    const members = all.filter((i) => i.agent === agent);
    const working = members.filter((i) => i.status === "working").length;
    const failed = members.filter((i) => i.status === "failed").length;
    const done = members.length - working - failed;
    const [one, many] = GROUP_NOUN[agent] ?? [agent, `${agent}s`];
    const parts = [`${working} ${working === 1 ? one : many} working`, `${done} done`, ...(failed ? [`${failed} failed`] : [])];
    const collapse = agent === "skeptic" && members.length > COLLAPSE_AFTER;
    const shown = collapse ? members.filter((i) => i.status === "working") : members;
    return {
      agent, title: GROUP_TITLE[agent] ?? `${fleetKindName(agent)}s`, header: parts.join(", "), collapsed: members.length - shown.length,
      rows: shown.map((i) => ({
        key: `${agent}:${i.instance}`, label: i.instance, status: i.status, action: fleetAction(i),
        outcome: i.status === "working" ? null : i.outcome || null, summary: i.summary || null,
      })),
    };
  });
}

/** Re-plans of the Lead Investigator across the papers in `s`, oldest first. */
export const planRevisions = (s: InvestigationViewState): PlanRevision[] => s.paperOrder.flatMap((id) => s.papers[id]?.revisions ?? []);

// ---- the live path ----------------------------------------------------------------------------------------------

export type StepState = "done" | "active" | "error" | "skipped";
export interface LiveStep { id: string; text: string; detail?: string; state: StepState; agent?: AgentKey }

const count = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const SUMMARY: [string, string, string][] = [["claims", "claim", "claims"], ["units", "text unit", "text units"], ["checks", "check", "checks"], ["failed", "failed", "failed"], ["findings", "finding", "findings"], ["verified", "verified", "verified"]];

function detailOf(tasks: TaskState[]): string | undefined {
  const parts: string[] = [];
  for (const [k, one, many] of SUMMARY) {
    const n = tasks.reduce((a, t) => a + (typeof t.outputs[k] === "number" ? (t.outputs[k] as number) : 0), 0);
    if (n > 0) parts.push(`${n} ${n === 1 ? one : many}`);
    if (parts.length === 2) break;
  }
  return parts.length ? parts.join(", ") : undefined;
}

/** The path of what has happened so far, in order, with what is happening now marked active. */
export function liveSteps(s: InvestigationViewState): LiveStep[] {
  const steps: LiveStep[] = [];
  const bad = s.files.filter((f) => f.status !== "accepted").length;
  if (s.files.length) {
    steps.push({
      id: "files", state: bad ? "error" : "done", text: count(s.files.length, "file") + " received",
      detail: bad ? `${bad} need${bad === 1 ? "s" : ""} attention` : `${s.files.length} accepted`,
    });
  }
  if (s.transcript) steps.push({ id: "voice", state: "done", text: "Transcription complete" });
  if (s.announced) steps.push({ id: "started", state: "done", text: "Investigation started" });
  if (s.intent) {
    const bits = [`${s.intent.depth} review`, ...(s.intent.skip.length ? [`skipping ${s.intent.skip.join(", ")}`] : [])];
    steps.push({ id: "intent", state: "done", text: "Request understood", detail: bits.join("; ") });
  }
  const tasks = Object.values(s.tasks);
  for (const key of STEP_ORDER) {
    const group = tasks.filter((t) => t.key === key);
    if (!group.length) continue;
    const working = group.some((t) => t.status === "working");
    const failed = group.some((t) => t.status === "failed");
    const ran = group.filter((t) => t.status === "completed" || t.status === "partial");
    const waiting = group.some((t) => t.status === "queued");
    const skipped = group.filter((t) => t.status === "blocked" || t.status === "not_applicable");
    const agent = group[0].agent;
    if (working) {
      steps.push({ id: key, state: stopped(s) ? "error" : "active", text: stopped(s) ? `${DONE[key]} stopped` : WORKING[key].replace("...", ""), agent });
    } else if (failed) {
      steps.push({ id: key, state: "error", text: `${WORKING[key].replace("...", "")}: could not finish`, agent,
        detail: group.find((t) => t.status === "failed")?.errors[0] });
    } else if (ran.length && !waiting) {
      steps.push({ id: key, state: "done", text: DONE[key], agent, detail: detailOf(ran) });
    } else if (skipped.length === group.length) {
      steps.push({ id: key, state: "skipped", text: `${DONE[key].replace(/ (parsed|extracted|reviewed|checked|analyzed|audited|mapped|validated|written|planned)$/, "")} skipped`,
        agent, detail: skipped[0].reason ?? undefined });
    }
  }
  const fs = Object.values(s.findings);
  if (fs.length) {
    const open = fs.filter((f) => f.stage === "needs_verification").length;
    steps.push({
      id: "findings", state: open ? "active" : "done", agent: "evidence_guardian",
      text: open ? `Verifying ${count(open, "finding")}` : `${count(fs.length, "finding")} settled`,
      detail: `${fs.filter((f) => f.stage === "verified").length} verified, ${fs.filter((f) => f.stage === "rejected").length} rejected`,
    });
  }
  const working = new Set(Object.values(s.papers).flatMap((p) => p.fleet.filter((i) => i.status === "working").map((i) => `${i.agent}:${i.instance}`)));
  for (const f of s.feed.filter((x) => x.fleet).slice(-FLEET_STEPS)) {
    const m = f.fleet!;
    const live = m.kind === "spawned" && working.has(`${m.agent}:${m.instance}`) && !stopped(s);
    steps.push({
      id: `fleet-${f.seq}`, text: f.text, agent: m.kind === "revised" ? "lead_investigator" : undefined,
      state: m.outcome === "failed" ? "error" : live ? "active" : "done",
    });
  }
  if (s.collection === "running") steps.push({ id: "collection", state: "active", text: "Comparing the papers" });
  if (s.collection === "done") steps.push({ id: "collection", state: "done", text: "Collection compared" });
  if (s.status === "done") steps.push({ id: "complete", state: "done", text: "Investigation complete" });
  if (s.status === "failed") steps.push({ id: "failed", state: "error", text: "Investigation failed", detail: s.error ?? undefined });
  if (s.status === "interrupted") steps.push({ id: "interrupted", state: "error", text: "Investigation interrupted", detail: s.error ?? undefined });
  return steps;
}

const TASKS_PER_PAPER = STEP_ORDER.length;

/** Share of the planned work that has finished. The denominator is fixed (ten steps per paper) so it never moves back. */
export function progressOf(s: InvestigationViewState): { value: number; label: string } {
  if (s.status === "done") return { value: 100, label: "Complete" };
  const papers = Math.max(s.paperOrder.length, 1);
  const finished = Object.values(s.tasks).filter((t) => FINISHED.includes(t.status)).length;
  const value = Math.min(99, Math.round((100 * finished) / (TASKS_PER_PAPER * papers)));
  return { value: s.announced ? value : 0, label: stopped(s) ? "Stopped" : s.announced ? `${finished} of ${TASKS_PER_PAPER * papers} steps` : "Not started" };
}

/** The phases for the compact strip: the two set-up steps, then the three review phases. */
export type StripKey = "upload" | "instruction" | "investigation" | "verification" | "dossier";
export interface StripItem { key: StripKey; label: string; state: "pending" | "active" | "done" | "stopped" }
const STRIP: { key: StripKey; label: string }[] = [
  { key: "upload", label: "Add papers" }, { key: "instruction", label: "Instruction" }, { key: "investigation", label: "Investigation" },
  { key: "verification", label: "Evidence & Verification" }, { key: "dossier", label: "Dossier" },
];

/** On the landing screen: `landing` carries what the user has done so far. In the workspace: the phase from the events. */
export function stripItems(s: InvestigationViewState | null, landing?: { papers: number; instruction: boolean }): StripItem[] {
  let active: number;
  let allDone = false;
  if (!s || !s.announced) {
    active = !landing || landing.papers === 0 ? 0 : 1;
  } else {
    const p = currentPhase(s);
    allDone = p === "complete";
    active = p === "complete" ? 4 : p === "idle" ? 2 : p === "investigation" ? 2 : p === "verification" ? 3 : 4;
  }
  const halted = s ? stopped(s) : false;
  return STRIP.map((it, i) => ({
    ...it,
    state: allDone || i < active ? "done" : i === active ? (halted ? "stopped" : "active") : "pending",
  }));
}

/** The setup progress shown on the landing screen. */
export function setupProgress(a: { papers: number; instructionStarted: boolean; starting: boolean }): { value: number; label: string } {
  const value = (a.papers > 0 ? 40 : 0) + (a.instructionStarted ? 30 : 0) + (a.starting ? 30 : 0);
  return { value, label: a.starting ? "Starting" : a.papers === 0 ? "Add a paper to begin" : a.instructionStarted ? "Ready to start" : "Add an instruction (optional)" };
}
