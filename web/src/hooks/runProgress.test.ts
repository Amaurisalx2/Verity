import { describe, expect, it } from "vitest";
import type { RunStatus } from "../api/types";
import { fromStatus, initialProgress, parseEvent, reduceEvent, type RunEvent } from "./runProgress";

const play = (events: RunEvent[], from = initialProgress()) => events.reduce(reduceEvent, from);

describe("reduceEvent", () => {
  it("tracks a task from started to completed with seconds", () => {
    let s = play([{ type: "investigation.created" }, { type: "agent.started", paper_id: "P1", stage: "S1" }]);
    expect(s.status).toBe("running");
    expect(s.papers[0].stages.S1.state).toBe("running");
    expect(s.papers[0].state).toBe("running");
    s = play([{ type: "agent.completed", paper_id: "P1", stage: "S1", status: "completed", seconds: 1.5 }], s);
    expect(s.papers[0].stages.S1).toEqual({ state: "done", seconds: 1.5 });
  });

  it("maps failed and skipped agents and ignores stages outside the matrix", () => {
    const s = play([
      { type: "agent.failed", paper_id: "P1", stage: "S4c", seconds: 2 },
      { type: "agent.skipped", paper_id: "P1", stage: "S3", status: "blocked" },
      { type: "agent.completed", paper_id: "P1", stage: "S0", seconds: 0.1 },
    ]);
    expect(s.papers[0].stages.S4c.state).toBe("failed");
    expect(s.papers[0].stages.S3.state).toBe("skipped");
    expect(Object.keys(s.papers[0].stages)).toHaveLength(9);
  });

  it("does not regress a finished stage when a snapshot is replayed", () => {
    const s = play(
      [{ type: "agent.started", paper_id: "P1", stage: "S1" }],
      play([{ type: "agent.completed", paper_id: "P1", stage: "S1", seconds: 1 }]),
    );
    expect(s.papers[0].stages.S1.state).toBe("done");
  });

  it("routes the collection events to the collection cell", () => {
    let s = play([{ type: "collection.started" }]);
    expect(s.collection.state).toBe("running");
    expect(s.papers).toHaveLength(0);
    s = play([{ type: "collection.completed" }], s);
    expect(s.collection.state).toBe("done");
  });

  it("dossier.generated records the outcome and paper.finished marks unrun stages skipped", () => {
    const s = play([
      { type: "agent.completed", paper_id: "P1", stage: "S1", seconds: 1 },
      { type: "dossier.generated", paper_id: "P1", recommendation: "Reject", confidence: "high", verified_findings: 3, discrepancies: 2 },
      { type: "paper.finished", paper_id: "P1" },
    ]);
    const p = s.papers[0];
    expect(p).toMatchObject({ state: "done", recommendation: "Reject", confidence: "high", verified_findings: 3, discrepancies: 2 });
    expect(p.stages.S1.state).toBe("done");
    expect(p.stages.S6.state).toBe("skipped");
  });

  it("investigation.completed and investigation.failed set the final status", () => {
    expect(play([{ type: "investigation.failed", status: "failed" }]).status).toBe("failed");
    expect(play([{ type: "investigation.completed", status: "done" }]).status).toBe("done");
  });
});

describe("fromStatus and parseEvent", () => {
  it("builds the matrix from a status payload", () => {
    const status: RunStatus = {
      run: { run_id: "r", created_at: "", status: "running", papers: 1, options: {}, provenance: "live" },
      collection_state: "pending",
      papers: [{ paper_id: "P1", state: "running", stages: [{ stage: "S1", state: "done", seconds: 2, detail: {} }, { stage: "S4a", state: "running", detail: {} }] }],
    };
    const s = fromStatus(status);
    expect(s.papers[0].stages.S1).toEqual({ state: "done", seconds: 2 });
    expect(s.papers[0].stages.S4a).toEqual({ state: "running", seconds: null });
    expect(s.papers[0].stages.S6.state).toBe("pending");
  });

  it("parses only JSON objects with a type", () => {
    expect(parseEvent('{"type":"investigation.created"}')).toEqual({ type: "investigation.created" });
    expect(parseEvent("nope")).toBeNull();
    expect(parseEvent("{}")).toBeNull();
  });
});
