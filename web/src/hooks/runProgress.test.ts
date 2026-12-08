import { describe, expect, it } from "vitest";
import type { RunStatus } from "../api/types";
import { fromStatus, initialProgress, parseEvent, reduceEvent, type RunEvent } from "./runProgress";

const play = (events: RunEvent[], from = initialProgress()) => events.reduce(reduceEvent, from);

describe("reduceEvent", () => {
  it("tracks a stage from started to finished with seconds", () => {
    let s = play([{ type: "run_started" }, { type: "stage_started", paper_id: "P1", stage: "S1" }]);
    expect(s.status).toBe("running");
    expect(s.papers[0].stages.S1.state).toBe("running");
    expect(s.papers[0].state).toBe("running");
    s = play([{ type: "stage_finished", paper_id: "P1", stage: "S1", status: "done", seconds: 1.5 }], s);
    expect(s.papers[0].stages.S1).toEqual({ state: "done", seconds: 1.5 });
  });

  it("maps error statuses and error payloads to failed, skipped to skipped", () => {
    const s = play([
      { type: "stage_finished", paper_id: "P1", stage: "S4c", status: "planner_error", seconds: 2 },
      { type: "stage_finished", paper_id: "P1", stage: "S2", error: "boom" },
      { type: "stage_finished", paper_id: "P1", stage: "S3", status: "skipped" },
    ]);
    expect(s.papers[0].stages.S4c.state).toBe("failed");
    expect(s.papers[0].stages.S2.state).toBe("failed");
    expect(s.papers[0].stages.S3.state).toBe("skipped");
  });

  it("maps the skeptic sub-stage onto S5 and ignores non-matrix stages", () => {
    const s = play([
      { type: "stage_finished", paper_id: "P1", stage: "S5-guard-skeptic", status: "done", seconds: 3 },
      { type: "stage_finished", paper_id: "P1", stage: "analysis", seconds: 9 },
    ]);
    expect(s.papers[0].stages.S5.state).toBe("done");
    expect(Object.keys(s.papers[0].stages)).toHaveLength(9);
  });

  it("does not regress a finished stage when a snapshot is replayed", () => {
    const s = play(
      [{ type: "stage_started", paper_id: "P1", stage: "S1" }],
      play([{ type: "stage_finished", paper_id: "P1", stage: "S1", status: "done", seconds: 1 }]),
    );
    expect(s.papers[0].stages.S1.state).toBe("done");
  });

  it("routes S7 without a paper to the collection cell", () => {
    let s = play([{ type: "stage_started", paper_id: null, stage: "S7" }]);
    expect(s.collection.state).toBe("running");
    expect(s.papers).toHaveLength(0);
    s = play([{ type: "stage_finished", paper_id: null, stage: "S7", status: "done", seconds: 4 }], s);
    expect(s.collection).toEqual({ state: "done", seconds: 4 });
  });

  it("paper_finished records the outcome and marks unrun stages skipped", () => {
    const s = play([
      { type: "stage_finished", paper_id: "P1", stage: "S1", status: "done", seconds: 1 },
      { type: "paper_finished", paper_id: "P1", recommendation: "Reject", confidence: "high", verified_findings: 3, discrepancies: 2 },
    ]);
    const p = s.papers[0];
    expect(p).toMatchObject({ state: "done", recommendation: "Reject", confidence: "high", verified_findings: 3, discrepancies: 2 });
    expect(p.stages.S1.state).toBe("done");
    expect(p.stages.S6.state).toBe("skipped");
  });

  it("run_finished sets the final status", () => {
    expect(play([{ type: "run_finished", status: "failed" }]).status).toBe("failed");
    expect(play([{ type: "run_finished", status: "done" }]).status).toBe("done");
  });
});

describe("fromStatus and parseEvent", () => {
  it("builds the matrix from a status payload", () => {
    const status: RunStatus = {
      run: { run_id: "r", created_at: "", status: "running", papers: 1, options: {} },
      collection_state: "pending",
      papers: [{ paper_id: "P1", state: "running", stages: [{ stage: "S1", state: "done", seconds: 2, detail: {} }, { stage: "S4a", state: "running", detail: {} }] }],
    };
    const s = fromStatus(status);
    expect(s.papers[0].stages.S1).toEqual({ state: "done", seconds: 2 });
    expect(s.papers[0].stages.S4a).toEqual({ state: "running", seconds: null });
    expect(s.papers[0].stages.S6.state).toBe("pending");
  });

  it("parses only JSON objects with a type", () => {
    expect(parseEvent('{"type":"run_started"}')).toEqual({ type: "run_started" });
    expect(parseEvent("nope")).toBeNull();
    expect(parseEvent("{}")).toBeNull();
  });
});
