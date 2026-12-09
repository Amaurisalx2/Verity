import { describe, expect, it } from "vitest";
import { foldEvents, type InvestigationEvent } from "@/state/investigation";
import { fleetGroups, fleetAction, liveSteps, progressOf, setupProgress, stripItems, teamMembers, unusedAgents } from "./liveModel";

let n = 0;
const ev = (type: string, extra: Record<string, unknown> = {}): InvestigationEvent => ({ seq: ++n, type, ts: 1000 + n, ...extra });
const task = (type: string, key: string, agent: string, extra: Record<string, unknown> = {}) =>
  ev(type, { paper_id: "P1", task_id: `P1:${key}`, key, agent, title: key, stage: "S", ...extra });
const begin = () => [ev("investigation.created", { run_id: "r" }), ev("investigation.started"),
  ev("investigation.intent", { instruction: "go", source: "text", depth: "standard", focus: [], skip: [], interpreted_by: "keywords", papers: ["P1"] })];

describe("the research team", () => {
  it("shows only agents that have started, with what each is doing in a few words", () => {
    expect(teamMembers(foldEvents([...begin()]))).toEqual([]);
    const s = foldEvents([...begin(), task("agent.started", "ingest", "research"), task("agent.started", "stat", "statistical", { phase: "verification" })]);
    expect(teamMembers(s).map((m) => [m.name, m.action, m.state])).toEqual([
      ["Research Agent", "Parsing documents...", "working"], ["Statistical Auditor", "Checking statistics...", "working"]]);
  });

  it("reports finished, waiting, failed and stopped agents honestly", () => {
    const done = foldEvents([task("agent.completed", "stat", "statistical", { status: "completed" })]);
    expect(teamMembers(done)[0]).toMatchObject({ action: "Statistics checked", state: "done" });
    const waiting = foldEvents([task("agent.completed", "ingest", "research", { status: "completed" }),
      ev("investigation.plan.created", { paper_id: "P1", tasks: [{ key: "evidence", agent: "research", action: "run", reason: null }] })]);
    expect(teamMembers(waiting)[0]).toMatchObject({ action: "Waiting...", state: "waiting" });
    const failed = foldEvents([task("agent.failed", "code", "reproducibility", { errors: ["x"] })]);
    expect(teamMembers(failed)[0]).toMatchObject({ action: "Could not finish", state: "failed" });
    const cut = foldEvents([...begin(), task("agent.started", "claims", "research"), ev("investigation.interrupted", { reason: "restart" })]);
    expect(teamMembers(cut)[0]).toMatchObject({ action: "Stopped", state: "stopped" });
  });

  it("explains agents that were not used", () => {
    const s = foldEvents([ev("investigation.plan.created", { paper_id: "P1", tasks: [
      { key: "code", agent: "reproducibility", action: "not_applicable", reason: "no code was supplied" }] }),
      task("agent.skipped", "code", "reproducibility", { status: "not_applicable", reason: "no code was supplied" })]);
    expect(unusedAgents(s)).toEqual([{ agent: "reproducibility", name: "Reproducibility Agent", reason: "no code was supplied" }]);
    expect(unusedAgents(foldEvents(begin()))).toEqual([]);
  });
});

describe("the live path and its progress", () => {
  it("lists files, transcript, request, steps and findings in order with the running step active", () => {
    const file = { file_id: "f1", name: "a.pdf", paper_id: "a", role: "paper", size: 1, kind: "paper_pdf", status: "accepted", detail: "" };
    const s = foldEvents([ev("document.uploaded", { file }), ev("voice.transcribed", { text: "hi" }), ...begin(),
      task("agent.completed", "ingest", "research", { status: "completed", outputs: { units: 40 } }),
      task("agent.started", "claims", "research"),
      ev("finding.detected", { paper_id: "P1", ref: "a", title: "T", agent: "statistical", class_: "verified_discrepancy" })]);
    const steps = liveSteps(s);
    expect(steps.map((x) => x.id)).toEqual(["files", "voice", "started", "intent", "ingest", "claims", "findings"]);
    expect(steps.find((x) => x.id === "ingest")).toMatchObject({ state: "done", text: "Documents parsed", detail: "40 text units" });
    expect(steps.find((x) => x.id === "claims")).toMatchObject({ state: "active", text: "Extracting key claims" });
    expect(steps.find((x) => x.id === "findings")).toMatchObject({ state: "active", text: "Verifying 1 finding" });
  });

  it("uses the singular for one of something", () => {
    const s = foldEvents([task("agent.completed", "data", "data", { status: "completed", outputs: { checks: 1 } })]);
    expect(liveSteps(s).find((x) => x.id === "data")?.detail).toBe("1 check");
  });

  it("marks skipped steps with their reason and failures as errors", () => {
    const s = foldEvents([task("agent.skipped", "code", "reproducibility", { status: "not_applicable", reason: "no code was supplied" }),
      task("agent.failed", "stat", "statistical", { errors: ["boom"] })]);
    expect(liveSteps(s).find((x) => x.id === "code")).toMatchObject({ state: "skipped", text: "Code skipped", detail: "no code was supplied" });
    expect(liveSteps(s).find((x) => x.id === "stat")).toMatchObject({ state: "error", detail: "boom" });
  });

  it("progress counts finished steps against a fixed total and never moves backwards", () => {
    expect(progressOf(foldEvents([])).value).toBe(0);
    const a = foldEvents([...begin(), task("agent.completed", "ingest", "research", { status: "completed" }), task("agent.completed", "claims", "research", { status: "completed" })]);
    const b = foldEvents([ev("investigation.plan.created", { paper_id: "P1", tasks: ["stat", "data", "code", "method", "evidence", "guardian", "writers"].map((k) => ({ key: k, agent: "statistical", action: "run", reason: null })) })], a);
    expect(progressOf(a).value).toBe(20);
    expect(progressOf(b).value).toBeGreaterThanOrEqual(progressOf(a).value);
    expect(progressOf(foldEvents([...begin(), ev("investigation.completed")])).value).toBe(100);
  });
});

describe("the phase strip and setup progress", () => {
  it("on the landing screen the strip follows what the user has done", () => {
    expect(stripItems(null, { papers: 0, instruction: false }).map((i) => i.state)).toEqual(["active", "pending", "pending", "pending", "pending"]);
    expect(stripItems(null, { papers: 1, instruction: false }).map((i) => i.state)).toEqual(["done", "active", "pending", "pending", "pending"]);
  });
  it("in the workspace it follows the phase from the events, including stopped and complete", () => {
    const running = foldEvents([...begin(), ev("phase.investigation.completed", { paper_id: "P1" }), ev("phase.verification.started", { paper_id: "P1" })]);
    expect(stripItems(running).map((i) => i.state)).toEqual(["done", "done", "done", "active", "pending"]);
    expect(stripItems(foldEvents([...begin(), ev("investigation.interrupted", { reason: "r" })])).find((i) => i.state === "stopped")?.key).toBe("investigation");
    expect(stripItems(foldEvents([...begin(), ev("investigation.completed")])).every((i) => i.state === "done")).toBe(true);
  });
  it("setup progress rises with papers, instruction and start", () => {
    expect(setupProgress({ papers: 0, instructionStarted: false, starting: false }).value).toBe(0);
    expect(setupProgress({ papers: 1, instructionStarted: false, starting: false }).value).toBe(40);
    expect(setupProgress({ papers: 1, instructionStarted: true, starting: true })).toEqual({ value: 100, label: "Starting" });
  });
});

describe("the fleet rows", () => {
  const f = (type: string, extra: Record<string, unknown>) => ev(type, { paper_id: "P1", ...extra });
  const spawn = (agent: string, instance: string) => f("agent.spawned", { agent, instance, task: "t" });

  it("describes the latest action in words", () => {
    const act = (action: string, detail: string) => fleetAction({ agent: "investigator", instance: "C01", task: "", status: "working", steps: [{ n: 1, action, detail }] });
    expect(act("search", "response rate")).toBe('searching "response rate"');
    expect(act("read", "p1/s3/para1")).toBe("reading p1/s3/para1");
    expect(act("checks", "x")).toBe("checking the recomputations");
    expect(act("finish", "x")).toBe("finishing");
  });

  it("counts working and done per kind and collapses many finished skeptics", () => {
    const events = [spawn("investigator", "C01"), spawn("investigator", "C02"),
      f("agent.finished", { agent: "investigator", instance: "C02", outcome: "evidence", summary: "s", steps: 1 })];
    for (let i = 1; i <= 10; i++) events.push(spawn("skeptic", `F${i}`));
    for (let i = 1; i <= 9; i++) events.push(f("agent.finished", { agent: "skeptic", instance: `F${i}`, outcome: "upheld", summary: "", steps: 1 }));
    const [inv, sk] = fleetGroups(foldEvents(events));
    expect(inv.header).toBe("1 investigator working, 1 done");
    expect(inv.rows.map((r) => r.outcome)).toEqual([null, "evidence"]);
    expect(sk.header).toBe("1 skeptic working, 9 done");
    expect(sk.rows.map((r) => r.label)).toEqual(["F10"]);
    expect(sk.collapsed).toBe(9);
  });

  it("puts spawn, finish and re-plan in the path but nothing for steps", () => {
    const s = foldEvents([spawn("investigator", "C03"), f("agent.step", { agent: "investigator", instance: "C03", step: 1, action: "search", detail: "q" }),
      f("plan.revised", { reason: "empty", action: "widen" })]);
    const steps = liveSteps(s);
    expect(steps.map((x) => x.text)).toEqual(["Investigator C03 started: t", "Re-planned: empty → widen"]);
    expect(steps[0].state).toBe("active");
  });
});
