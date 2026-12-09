import { describe, expect, it } from "vitest";
import {
  agentStatus, currentPhase, findingsList, foldEvents, initialState, mergeSnapshot, reduceEvent, sphereState, type InvestigationEvent,
} from "./investigation";

let n = 0;
const ev = (type: string, extra: Record<string, unknown> = {}): InvestigationEvent => ({ seq: ++n, type, ts: 1000 + n, ...extra });
const agent = (type: string, key: string, agentName: string, extra: Record<string, unknown> = {}) =>
  ev(type, { paper_id: "P1", task_id: `P1:${key}`, key, agent: agentName, title: `${key} title`, stage: "S", ...extra });

const start = () => [ev("investigation.created", { run_id: "r1" }), ev("investigation.started"), ev("investigation.intent", { instruction: "go", source: "text", depth: "standard", focus: [], skip: [], interpreted_by: "keywords", papers: ["P1"] })];

describe("the sphere and phase follow the events", () => {
  it("is idle until the work is announced, then thinking while the paper is read", () => {
    expect(sphereState(initialState())).toBe("idle");
    expect(currentPhase(initialState())).toBe("idle");
    const s = foldEvents([...start(), ev("phase.investigation.started", { paper_id: "P1" }), agent("agent.started", "ingest", "research")]);
    expect(sphereState(s)).toBe("thinking");
    expect(currentPhase(s)).toBe("investigation");
  });

  it("deploys when the plan exists and investigates once a verification agent works", () => {
    const planned = foldEvents([...start(), ev("investigation.plan.created", { paper_id: "P1", claims: 2, tasks: [
      { key: "stat", agent: "statistical", action: "run", reason: null }, { key: "code", agent: "reproducibility", action: "not_applicable", reason: "no code was supplied" }] })]);
    expect(sphereState(planned)).toBe("deploying");
    expect(planned.tasks["P1:stat"].status).toBe("queued");
    expect(planned.tasks["P1:code"]).toMatchObject({ status: "not_applicable", reason: "no code was supplied" });
    const working = reduceEvent(planned, agent("agent.started", "stat", "statistical", { phase: "verification" }));
    expect(sphereState(working)).toBe("investigating");
    expect(agentStatus(working, "statistical")).toBe("working");
    expect(agentStatus(working, "reproducibility")).toBe("not_applicable");
  });

  it("listening is a local input state, and failure or interruption is an error state", () => {
    const s = foldEvents(start());
    expect(sphereState(s, { listening: true })).toBe("listening");
    expect(sphereState(reduceEvent(s, ev("investigation.interrupted", { reason: "the server restarted" })))).toBe("error");
    expect(sphereState(reduceEvent(s, ev("investigation.failed")))).toBe("error");
    const done = reduceEvent(s, ev("investigation.completed"));
    expect(sphereState(done)).toBe("complete");
    expect(currentPhase(done)).toBe("complete");
  });

  it("the phase is the earliest unfinished phase of any paper", () => {
    const s = foldEvents([...start(), ev("paper.started", { paper_id: "P2" }),
      ev("phase.investigation.completed", { paper_id: "P1" }), ev("phase.verification.started", { paper_id: "P1" })]);
    expect(currentPhase(s)).toBe("investigation"); // P2 has not left phase 1
    const both = foldEvents([ev("phase.investigation.completed", { paper_id: "P2" })], s);
    expect(currentPhase(both)).toBe("verification");
  });
});

describe("agents, tasks and the activity feed", () => {
  it("records outcomes, failures and skipped agents with their reasons, one feed line each", () => {
    const s = foldEvents([...start(),
      agent("agent.completed", "claims", "research", { status: "completed", outputs: { claims: 6 }, seconds: 2.5 }),
      agent("agent.failed", "stat", "statistical", { errors: ["RuntimeError: boom"], reason: "the task raised an error" }),
      agent("agent.skipped", "code", "reproducibility", { status: "not_applicable", reason: "no code was supplied" })]);
    expect(s.tasks["P1:claims"]).toMatchObject({ status: "completed", seconds: 2.5, outputs: { claims: 6 } });
    expect(s.tasks["P1:stat"]).toMatchObject({ status: "failed", errors: ["RuntimeError: boom"] });
    expect(agentStatus(s, "statistical")).toBe("failed");
    const texts = s.feed.map((f) => f.text);
    expect(texts).toContain('Research Agent finished "claims title" for P1 (6 claims).');
    expect(texts.some((t) => t.includes("could not finish") && t.includes("boom"))).toBe(true);
    expect(texts).toContain('Reproducibility Agent did not run "code title" for P1: no code was supplied.');
    expect(s.feed.find((f) => f.kind === "error")?.agent).toBe("statistical");
  });

  it("a paper with every task final is completed, and an agent mid-way is waiting", () => {
    const done = foldEvents([agent("agent.completed", "stat", "statistical", { status: "completed" })]);
    expect(agentStatus(done, "statistical")).toBe("completed");
    const waiting = foldEvents([agent("agent.completed", "ingest", "research", { status: "completed" }), ...[ev("investigation.plan.created", { paper_id: "P1", tasks: [{ key: "evidence", agent: "research", action: "run", reason: null }] })]]);
    expect(agentStatus(waiting, "research")).toBe("waiting");
  });

  it("collects claims, evidence counts, parse quality and the outcome per paper", () => {
    const s = foldEvents([...start(),
      ev("document.parsed", { paper_id: "P1", units: 40, pages: 6, warnings: 1, quality: "partial", limitations: ["table_extraction_failed"] }),
      ev("claim.extracted", { paper_id: "P1", claim_id: "C01", text: "A", kind: "primary", quantitative: true }),
      ev("evidence.mapped", { paper_id: "P1", claim_id: "C01", edges: 3 }),
      ev("dossier.generated", { paper_id: "P1", recommendation: "Major revision", confidence: "medium", verified_findings: 4, discrepancies: 1 }),
      ev("paper.finished", { paper_id: "P1" })]);
    const p = s.papers.P1;
    expect(p.parsed).toMatchObject({ units: 40, quality: "partial" });
    expect(p.claims).toEqual([{ claim_id: "C01", text: "A", kind: "primary", quantitative: true, evidence_edges: 3 }]);
    expect(p.outcome).toMatchObject({ recommendation: "Major revision", discrepancies: 1 });
    expect(p.finished).toBe(true);
  });
});

describe("findings move from needs verification to a settled state", () => {
  const detected = ev("finding.detected", { paper_id: "P1", ref: "abc", agent: "statistical", class_: "verified_discrepancy", title: "Sample size differs", statement: "s", severity: "high", claim_ids: ["C01"], locators: ["P1/paper.pdf#p1/abstract/para1"] });

  it("is announced as needing verification, then settled in place with the guardian's reasons", () => {
    let s = foldEvents([detected]);
    expect(findingsList(s)).toHaveLength(1);
    expect(findingsList(s)[0]).toMatchObject({ stage: "needs_verification", finding_id: null, agent: "statistical" });
    s = reduceEvent(s, ev("finding.verified", { paper_id: "P1", ref: "abc", finding_id: "F-001", title: "Sample size differs", severity: "high", confidence: "high", disposition: "accepted", reasons: [], checks: ["citation validated"], contributors: ["statistical", "evidence_guardian"] }));
    expect(findingsList(s)).toHaveLength(1);
    expect(findingsList(s)[0]).toMatchObject({ stage: "verified", finding_id: "F-001", confidence: "high", statement: "s" });
    expect(findingsList(s)[0].settled_seq).toBeGreaterThan(findingsList(s)[0].detected_seq);
    expect(s.feed.at(-1)?.text).toBe("Evidence Guardian verified: Sample size differs.");
  });

  it("shows rejection and lowered standing with the first reason", () => {
    let s = foldEvents([detected]);
    s = reduceEvent(s, ev("finding.rejected", { paper_id: "P1", ref: "abc", finding_id: "D-001", title: "Sample size differs", disposition: "rejected", reasons: ["skeptic_overturned"] }));
    expect(findingsList(s)[0].stage).toBe("rejected");
    expect(s.feed.at(-1)?.text).toBe("Evidence Guardian rejected: Sample size differs: skeptic_overturned.");
    const t = reduceEvent(foldEvents([detected]), ev("finding.revised", { paper_id: "P1", ref: "abc", title: "Sample size differs", disposition: "downgraded", reasons: ["less certain"] }));
    expect(findingsList(t)[0]).toMatchObject({ stage: "revised", disposition: "downgraded" });
  });

  it("a settling event for an unannounced finding still appears (confirmations)", () => {
    const s = foldEvents([ev("finding.verified", { paper_id: "P1", ref: "zzz", finding_id: "F-002", title: "Agrees", disposition: "accepted" })]);
    expect(findingsList(s)[0]).toMatchObject({ stage: "verified", finding_id: "F-002" });
  });
});

describe("replay and snapshots", () => {
  it("replaying the full stream over a fresh state gives the same state as live folding", () => {
    const events = [...start(), agent("agent.started", "stat", "statistical", { phase: "verification" }), agent("agent.completed", "stat", "statistical", { status: "completed" })];
    const live = events.reduce(reduceEvent, initialState());
    expect(foldEvents(events)).toEqual(live);
    expect(live.lastSeq).toBe(events[events.length - 1].seq);
  });

  it("collects uploaded files and the transcript, and a snapshot supplies the authoritative status", () => {
    const file = { file_id: "f001", name: "a.pdf", paper_id: "a", role: "paper", size: 1, kind: "paper_pdf", status: "accepted", detail: "3 page(s)" };
    let s = foldEvents([ev("investigation.created", { investigation: "r1", status: "draft" }), ev("document.uploaded", { file }), ev("voice.transcribed", { text: "review it" })]);
    expect(s.files).toEqual([file]);
    expect(s.transcript).toBe("review it");
    s = mergeSnapshot(s, { investigation_id: "r1", status: "interrupted", error: "restarted" });
    expect(s).toMatchObject({ id: "r1", status: "interrupted", error: "restarted" });
    expect(sphereState(s)).toBe("error");
  });

  it("ignores unknown events and keeps the feed bounded", () => {
    let s = initialState();
    for (let i = 0; i < 400; i++) s = reduceEvent(s, agent("agent.completed", "stat", "statistical", { status: "completed" }));
    expect(s.feed.length).toBe(300);
    expect(reduceEvent(s, ev("something.new")).feed).toHaveLength(300);
  });
});

describe("the agent fleet", () => {
  const fleet = (type: string, extra: Record<string, unknown>) => ev(type, { paper_id: "P1", ...extra });

  it("tracks interleaved instances separately and ignores repeated steps", () => {
    const s = foldEvents([
      fleet("agent.spawned", { agent: "investigator", instance: "C01", task: "t1" }),
      fleet("agent.spawned", { agent: "investigator", instance: "C02", task: "t2" }),
      fleet("agent.step", { agent: "investigator", instance: "C02", step: 1, action: "search", detail: "q" }),
      fleet("agent.step", { agent: "investigator", instance: "C01", step: 1, action: "read", detail: "p1/s1" }),
      fleet("agent.step", { agent: "investigator", instance: "C01", step: 1, action: "read", detail: "p1/s1" }),
      fleet("agent.finished", { agent: "investigator", instance: "C02", outcome: "failed", summary: "x", steps: 1 }),
    ]);
    const [c1, c2] = s.papers.P1.fleet;
    expect(c1).toMatchObject({ instance: "C01", task: "t1", status: "working", steps: [{ n: 1, action: "read", detail: "p1/s1" }] });
    expect(c2).toMatchObject({ instance: "C02", status: "failed", outcome: "failed", summary: "x" });
  });

  it("tolerates a step before its spawn and unknown or malformed events", () => {
    const s = foldEvents([fleet("agent.step", { agent: "skeptic", instance: "F1", step: 1, action: "checks", detail: "" }),
      fleet("agent.step", { agent: "skeptic" }), ev("agent.future", { paper_id: "P1" }), fleet("agent.finished", { agent: "skeptic", instance: "F1", outcome: "upheld", summary: "", steps: 1 })]);
    expect(s.papers.P1.fleet).toHaveLength(1);
    expect(s.papers.P1.fleet[0]).toMatchObject({ status: "done", outcome: "upheld" });
    expect(s.feed.some((f) => f.text.includes("Skeptic F1 finished: upheld"))).toBe(true);
  });
});
