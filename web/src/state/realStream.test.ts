import raw from "./fixtures/run-events.jsonl?raw";
import fleetRaw from "./fixtures/fleet-events.jsonl?raw";
import { fleetGroups, liveSteps, planRevisions } from "@/components/live/liveModel";
import { describe, expect, it } from "vitest";
import { agentStatus, currentPhase, findingsList, foldEvents, sphereState, type InvestigationEvent } from "./investigation";

// A real `events.jsonl` written by the pipeline (a model-less run of one synthetic paper). Folding it guards the reducer
// against drifting from the Python event vocabulary: hand-written test events cannot do that.
const events: InvestigationEvent[] = raw
  .split("\n").filter(Boolean).map((l) => JSON.parse(l));

describe("a real pipeline event stream", () => {
  const s = foldEvents(events);

  it("ends complete, in the last phase, with the sphere settled", () => {
    expect(s.status).toBe("done");
    expect(currentPhase(s)).toBe("complete");
    expect(sphereState(s)).toBe("complete");
    expect(s.collection).toBe("done");
    expect(s.lastSeq).toBe(events[events.length - 1].seq);
  });

  it("knows the plan, every task and a final state for each agent that had work", () => {
    const paper = s.papers["I02-1"];
    expect(paper.plan?.length).toBeGreaterThan(3);
    expect(paper.finished).toBe(true);
    expect(paper.phases).toEqual({ investigation: "done", verification: "done", dossier: "done" });
    const tasks = Object.values(s.tasks);
    expect(tasks.length).toBeGreaterThanOrEqual(8);
    expect(tasks.every((t) => t.status !== "working" && t.status !== "queued")).toBe(true);
    expect(tasks.find((t) => t.key === "claims")?.status).toBe("blocked"); // no model in this run
    expect(["completed", "partial"]).toContain(tasks.find((t) => t.key === "stat")?.status);
    expect(["completed", "partial"]).toContain(agentStatus(s, "statistical"));
    expect(agentStatus(s, "evidence_guardian")).toBe("completed");
  });

  it("settles every announced finding exactly once and records the outcome", () => {
    const list = findingsList(s);
    expect(list.length).toBeGreaterThan(0);
    expect(list.every((f) => f.stage !== "needs_verification" && f.settled_seq !== null && f.disposition !== null)).toBe(true);
    const detected = events.filter((e) => e.type === "finding.detected").length;
    const settled = events.filter((e) => ["finding.verified", "finding.revised", "finding.rejected"].includes(e.type)).length;
    expect(settled).toBeGreaterThanOrEqual(detected);
    expect(new Set(list.map((f) => f.ref)).size).toBe(list.length);
    expect(s.papers["I02-1"].outcome?.recommendation).toBeTruthy();
  });

  it("produces feed lines only from real events and none for an unknown type", () => {
    expect(s.feed.length).toBeGreaterThan(5);
    expect(s.feed.some((f) => f.kind === "agent" && f.text.includes("did not run"))).toBe(true);
    expect(foldEvents([...events, { type: "something.new", seq: 999 }]).feed).toHaveLength(s.feed.length);
  });
});

// Events of the agent fleet for one paper, interleaved as the backend emits them.
describe("an interleaved fleet event stream", () => {
  const fleetEvents: InvestigationEvent[] = fleetRaw.split("\n").filter(Boolean).map((l) => JSON.parse(l));
  const s = foldEvents(fleetEvents);
  const paper = s.papers["I02-1"];

  it("keeps one instance per agent and claim or finding, each with its own ordered steps", () => {
    expect(paper.fleet.map((i) => `${i.agent}:${i.instance}`)).toEqual([
      "investigator:C01", "investigator:C02", "investigator:C03", "skeptic:F-001", "skeptic:F-002"]);
    expect(paper.fleet[0].steps.map((x) => x.n)).toEqual([1, 2, 3, 4]);
    expect(paper.fleet[0]).toMatchObject({ status: "done", outcome: "evidence" });
    expect(paper.fleet[1]).toMatchObject({ status: "done", outcome: "nothing found" });
    expect(paper.fleet.every((i) => i.status !== "working")).toBe(true);
  });

  it("lets a retry after a failure reopen the instance and records the re-plan", () => {
    expect(paper.fleet[2]).toMatchObject({ status: "done", outcome: "evidence" });
    expect(paper.revisions).toEqual([{ reason: "C03 failed", action: "retry C03 with a broader search" }]);
  });

  it("replays to the same state and adds no feed line per step", () => {
    expect(foldEvents(fleetEvents)).toEqual(s);
    expect(s.feed.filter((f) => f.fleet).length).toBe(
      fleetEvents.filter((e) => ["agent.spawned", "agent.finished", "plan.revised"].includes(e.type)).length);
  });

  it("shows the team and the path from the same state", () => {
    const groups = fleetGroups(s);
    expect(groups.map((g) => [g.title, g.header])).toEqual([
      ["Claim investigators", "0 investigators working, 3 done"], ["Skeptics", "0 skeptics working, 2 done"]]);
    expect(planRevisions(s)).toHaveLength(1);
    const texts = liveSteps(s).map((x) => x.text);
    expect(texts).toContain("Investigator C03 started: Find the p-value source");
    expect(texts).toContain("Re-planned: C03 failed → retry C03 with a broader search");
  });
});
