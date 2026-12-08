import { describe, expect, it } from "vitest";
import { foldEvents, type InvestigationEvent } from "@/state/investigation";
import {
  activityLine, agentReason, emptyStateKind, agentLabel, clockTime, firstSentence, agentCards, agentHeadline, agentLatestOutput, answerModeLabel, auditLink, claimGroups, evidenceLabel, exampleQuestions,
  filterFeed, findingStageView, formatSeconds, locatorLabel, locatorPaper, outputRows, outputSummary, phaseSteps, scopeRows, scopeState,
  shareLink, splitRecordId, taskDependencies, taskStatusView, taskViewIn, visibleFindings,
} from "./present";

let n = 0;
const ev = (type: string, extra: Record<string, unknown> = {}): InvestigationEvent => ({ seq: ++n, type, ts: 1000 + n, ...extra });
const task = (type: string, pid: string, key: string, agent: string, extra: Record<string, unknown> = {}) =>
  ev(type, { paper_id: pid, task_id: `${pid}:${key}`, key, agent, title: `${key} title`, stage: "S", ...extra });
const start = (papers = ["P1"]) => [
  ev("investigation.started"),
  ev("investigation.intent", { instruction: "go", source: "text", depth: "standard", focus: [], skip: [], interpreted_by: "keywords", papers }),
];

describe("phase steps", () => {
  it("are all pending before the work is announced and all done when complete", () => {
    expect(phaseSteps(foldEvents([])).map((p) => p.status)).toEqual(["pending", "pending", "pending"]);
    const done = foldEvents([...start(), ev("investigation.completed")]);
    expect(phaseSteps(done).map((p) => p.status)).toEqual(["done", "done", "done"]);
  });

  it("marks earlier phases done and the current one active, following currentPhase", () => {
    const s = foldEvents([...start(), ev("phase.investigation.started", { paper_id: "P1" }), ev("phase.investigation.completed", { paper_id: "P1" }),
      ev("phase.verification.started", { paper_id: "P1" })]);
    expect(phaseSteps(s).map((p) => p.status)).toEqual(["done", "active", "pending"]);
  });

  it("shows the active phase as stopped when the run was interrupted", () => {
    const s = foldEvents([...start(), ev("phase.investigation.started", { paper_id: "P1" }), ev("investigation.interrupted", { reason: "restart" })]);
    expect(phaseSteps(s).map((p) => p.status)).toEqual(["stopped", "pending", "pending"]);
  });
});

describe("scoping by paper", () => {
  const events = [
    ...start(["P1", "P2"]),
    task("agent.started", "P1", "stat", "statistical"),
    task("agent.started", "P2", "stat", "statistical"),
    task("agent.completed", "P2", "stat", "statistical", { outputs: { checks: 4, passed: 3 }, status: "completed", seconds: 2 }),
    ev("finding.detected", { paper_id: "P1", ref: "a", title: "A", severity: "high", agent: "statistical" }),
    ev("finding.detected", { paper_id: "P2", ref: "b", title: "B", severity: "low", agent: "statistical" }),
    ev("investigation.failed", { error: "boom" }),
  ];
  const s = foldEvents(events);

  it("keeps only that paper's tasks, findings and feed, plus feed items that belong to no paper", () => {
    const p1 = scopeState(s, "P1");
    expect(Object.keys(p1.tasks)).toEqual(["P1:stat"]);
    expect(visibleFindings(p1, null).map((f) => f.title)).toEqual(["A"]);
    expect(p1.feed.every((f) => !f.paper_id || f.paper_id === "P1")).toBe(true);
    expect(p1.feed.some((f) => f.kind === "error" && !f.paper_id)).toBe(true);
  });

  it("is the identity without a filter", () => {
    expect(scopeState(s, null)).toBe(s);
    expect(filterFeed(s.feed, null)).toBe(s.feed);
  });

  it("scopes the agent status: working on P1 only shows as working when P1 is selected", () => {
    expect(agentCards(scopeState(s, "P1")).find((c) => c.agent === "statistical")?.status).toBe("working");
    expect(agentCards(scopeState(s, "P2")).find((c) => c.agent === "statistical")?.status).toBe("completed");
  });

  it("lists findings newest first", () => {
    expect(visibleFindings(s, null).map((f) => f.title)).toEqual(["B", "A"]);
  });
});

describe("agent cards", () => {
  const s = foldEvents([
    ...start(),
    task("agent.completed", "P1", "claims", "research", { outputs: { claims: 6, dropped: 1 }, status: "completed" }),
    task("agent.started", "P1", "stat", "statistical"),
    ev("investigation.plan.created", { paper_id: "P1", claims: 6, tasks: [
      { key: "code", agent: "reproducibility", action: "not_applicable", reason: "no code was supplied" }] }),
  ]);

  it("reports the working task as the headline and the latest output as a count", () => {
    expect(agentHeadline(s, "statistical")).toBe("stat title");
    expect(agentLatestOutput(s, "research")).toBe("6 claims, 1 dropped");
  });

  it("falls back to the reason when an agent did not run, and to nothing for an agent with no task", () => {
    expect(agentLatestOutput(s, "reproducibility")).toBeNull();
    expect(agentReason(s, "reproducibility")).toBe("no code was supplied");
    expect(agentCards(s).find((c) => c.agent === "reproducibility")?.reason).toBe("no code was supplied");
    expect(agentHeadline(s, "data")).toBeNull();
    expect(agentLatestOutput(s, "data")).toBeNull();
  });

  it("returns all eight agents with a status label", () => {
    const cards = agentCards(s);
    expect(cards).toHaveLength(8);
    expect(cards.find((c) => c.agent === "statistical")?.view.label).toBe("Working");
    expect(cards.find((c) => c.agent === "reproducibility")?.view.label).toBe("Not applicable");
  });

  it("names the paper when several are under review", () => {
    const m = foldEvents([...start(["P1", "P2"]), task("agent.started", "P2", "stat", "statistical")]);
    expect(agentHeadline(m, "statistical")).toBe("stat title (P2)");
  });
});

describe("a stopped run", () => {
  const live = [...start(), task("agent.started", "P1", "stat", "statistical")];
  it("shows a working agent as working while the run is live", () => {
    const c = agentCards(foldEvents(live)).find((x) => x.agent === "statistical")!;
    expect(c).toMatchObject({ stopped: false });
    expect(c.view.label).toBe("Working");
  });
  it("shows it as stopped, not working, once the run was interrupted or failed", () => {
    for (const end of [ev("investigation.interrupted", { reason: "restart" }), ev("investigation.failed", { error: "x" })]) {
      const s = foldEvents([...live, end]);
      const c = agentCards(s).find((x) => x.agent === "statistical")!;
      expect(c).toMatchObject({ stopped: true });
      expect(c.view.label).toBe("Stopped before finishing");
      expect(taskViewIn(s, s.tasks["P1:stat"]).label).toBe("Stopped before finishing");
    }
  });
});

describe("status and stage presentation", () => {
  it("covers every task status with a label and falls back for unknown ones", () => {
    expect(taskStatusView("partial").label).toBe("Completed with limitations");
    expect(taskStatusView("not_applicable").label).toBe("Not applicable");
    expect(taskStatusView("something_new")).toMatchObject({ label: "something new", tone: "neutral" });
  });

  it("maps finding stages and dispositions to the wording of the spec", () => {
    expect(findingStageView({ stage: "needs_verification", disposition: null })).toMatchObject({ label: "Needs verification", settled: false });
    expect(findingStageView({ stage: "verified", disposition: "accepted" }).label).toBe("Verified");
    expect(findingStageView({ stage: "revised", disposition: "revised" }).label).toBe("Revised");
    expect(findingStageView({ stage: "revised", disposition: "downgraded" }).label).toBe("Downgraded");
    expect(findingStageView({ stage: "rejected", disposition: "rejected" })).toMatchObject({ label: "Rejected", muted: true });
  });
});

describe("activity line", () => {
  it("is null with no events and the last feed item otherwise", () => {
    expect(activityLine(foldEvents([]))).toBeNull();
    const s = foldEvents([...start(), ev("document.parsed", { paper_id: "P1", units: 10, pages: 2, quality: "full" })]);
    expect(activityLine(s)?.text).toMatch(/Parsed P1/);
  });
});

describe("dependencies", () => {
  const s = foldEvents([
    ...start(),
    task("agent.completed", "P1", "ingest", "research", { status: "completed" }),
    task("agent.started", "P1", "claims", "research"),
    task("agent.started", "P1", "stat", "statistical"),
    task("agent.started", "P1", "guardian", "evidence_guardian"),
  ]);

  it("derives them from the task key", () => {
    const deps = taskDependencies(s, s.tasks["P1:guardian"]).map((d) => d.key);
    expect(deps).toEqual(["stat", "data", "code", "method", "evidence"]);
    expect(taskDependencies(s, s.tasks["P1:stat"]).map((d) => d.key)).toEqual(["ingest", "claims"]);
    expect(taskDependencies(s, s.tasks["P1:ingest"])).toEqual([]);
  });

  it("attaches the state of each dependency in the same paper, or null when it is not in the plan", () => {
    const deps = taskDependencies(s, s.tasks["P1:stat"]);
    expect(deps[0].status?.label).toBe("Completed");
    expect(deps[1].status?.label).toBe("Working");
    expect(taskDependencies(s, s.tasks["P1:guardian"])[1].status).toBeNull();
  });
});

describe("outputs and numbers", () => {
  it("summarizes known counts and ignores the rest", () => {
    expect(outputSummary({ claims: 6, note: "x", verified: 2 })).toBe("6 claims, 2 verified");
    expect(outputSummary({})).toBe("");
  });
  it("renders output rows readably", () => {
    expect(outputRows({ not_run: 2, flags: ["a"], x: null })).toEqual([
      { label: "Not run", value: "2" }, { label: "Flags", value: '["a"]' }, { label: "X", value: "none" }]);
  });
  it("formats durations", () => {
    expect(formatSeconds(null)).toBeNull();
    expect(formatSeconds(0.2)).toBe("under 1 s");
    expect(formatSeconds(2.34)).toBe("2.3 s");
    expect(formatSeconds(75)).toBe("1 min 15 s");
  });
});

describe("links", () => {
  it("builds the legacy audit link with the finding and locator the paper screen reads", () => {
    expect(auditLink("r 1", "P01")).toBe("/run/r%201/paper/P01");
    expect(auditLink("r1", "P01", { findingId: "F-001", locator: "P01/paper.pdf#p1" })).toBe("/run/r1/paper/P01?finding=F-001&locator=P01%2Fpaper.pdf%23p1");
  });
  it("resolves the paper of a locator and a short label", () => {
    expect(locatorPaper("P02/paper.pdf#p3/u4", ["P01", "P02"], "P01")).toBe("P02");
    expect(locatorPaper("other/x#1", ["P01"], "P01")).toBe("P01");
    expect(locatorLabel("P01/paper.pdf#p3/u4")).toBe("paper.pdf p3/u4");
    expect(locatorLabel("P01/code/analysis.py#L9-9")).toBe("analysis.py L9-9");
    expect(locatorLabel("P01/data/t.csv")).toBe("t.csv");
  });
  it("splits Ask the Auditor record ids", () => {
    expect(splitRecordId("P01:F-001")).toEqual({ paperId: "P01", findingId: "F-001" });
    expect(splitRecordId("F-001")).toEqual({ paperId: null, findingId: "F-001" });
  });
  it("makes a read-only share link from the current page, replacing any previous query", () => {
    expect(shareLink("http://h/i/abc?share=old#x", "tok")).toBe("http://h/i/abc?share=tok");
  });
});

describe("ask the auditor", () => {
  it("offers finding questions only when findings exist", () => {
    expect(exampleQuestions({ findingOrder: [] })).toEqual([
      "Did you actually reproduce the main result?", "What would the authors need to clarify?", "Which steps were skipped?"]);
    const q = exampleQuestions({ findingOrder: ["P1:a"] });
    expect(q).toHaveLength(5);
    expect(q[0]).toBe("Why did you flag the first finding?");
    expect(q).toContain("Which findings are still uncertain?");
  });
  it("labels the answer mode", () => {
    expect(answerModeLabel("model")).toBe("Written from the stored records by the model");
    expect(answerModeLabel("records")).toBe("Assembled from the stored records");
  });
});

describe("scope and claims", () => {
  it("says when the request was read by keywords", () => {
    const s = foldEvents(start());
    const rows = scopeRows(s.intent!);
    expect(rows.find((r) => r.label === "Interpreted by")?.value).toMatch(/keyword/);
    expect(rows.find((r) => r.label === "Skipped steps")?.value).toBe("none");
  });
  it("groups claims by paper and words the evidence edges", () => {
    const s = foldEvents([...start(["P1", "P2"]), ev("claim.extracted", { paper_id: "P1", claim_id: "C1", text: "t", kind: "result" }),
      ev("evidence.mapped", { paper_id: "P1", claim_id: "C1", edges: 3 })]);
    expect(claimGroups(s, null).map((g) => g.paperId)).toEqual(["P1", "P2"]);
    expect(claimGroups(s, "P2")[0].claims).toEqual([]);
    expect(claimGroups(s, "P1")[0].claims[0].evidence_edges).toBe(3);
    expect(evidenceLabel(null)).toBe("evidence not mapped yet");
    expect(evidenceLabel(0)).toBe("no evidence links found");
    expect(evidenceLabel(1)).toBe("1 evidence link");
    expect(evidenceLabel(3)).toBe("3 evidence links");
  });
});

describe("text helpers", () => {
  it("takes the first sentence", () => {
    expect(firstSentence("The p-value is 0.04. It was reported as 0.01.")).toBe("The p-value is 0.04.");
    expect(firstSentence("  no end  here ")).toBe("no end here");
    expect(firstSentence("Value 3.5 is off. Next")).toBe("Value 3.5 is off.");
  });
  it("names agents from keys and leaves other contributors readable", () => {
    expect(agentLabel("statistical")).toBe("Statistical Auditor");
    expect(agentLabel("skeptic_pass")).toBe("skeptic pass");
  });
  it("prints no time without a timestamp", () => {
    expect(clockTime(null)).toBe("");
    expect(clockTime(1700000000)).not.toBe("");
  });
});

describe("empty states", () => {
  it("tells a draft, a queued run and a run that wrote no events apart", () => {
    expect(emptyStateKind(foldEvents([]))).toBe("draft");
    expect(emptyStateKind({ ...foldEvents([]), status: "queued" })).toBe("queued");
    expect(emptyStateKind({ ...foldEvents([]), status: "running" })).toBe("starting");
    expect(emptyStateKind({ ...foldEvents([]), status: "done" })).toBe("legacy");
  });
  it("shows nothing special once events exist, or when the run failed or was interrupted", () => {
    expect(emptyStateKind(foldEvents(start()))).toBeNull();
    expect(emptyStateKind({ ...foldEvents([]), status: "failed" })).toBeNull();
    expect(emptyStateKind({ ...foldEvents([]), status: "interrupted" })).toBeNull();
  });
});
