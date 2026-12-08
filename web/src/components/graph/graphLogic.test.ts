import { describe, expect, it } from "vitest";
import { citationForNode, impactedClaims, layoutGraph, looksLikeLocator, nodeStatus } from "./graphLogic";

type N = { node_id: string; node_type: "claim" | "table" | "code_file" | "analysis" | "check"; label: string };
const nodes: N[] = [
  { node_id: "C1", node_type: "claim", label: "c1" },
  { node_id: "C2", node_type: "claim", label: "c2" },
  { node_id: "C3", node_type: "claim", label: "c3" },
  { node_id: "P/paper.pdf#p3/t1", node_type: "table", label: "Table 1" },
  { node_id: "P/code/run.py#L1-9", node_type: "code_file", label: "run" },
  { node_id: "A1", node_type: "analysis", label: "an" },
];
const edges = [
  { src: "C1", dst: "P/paper.pdf#p3/t1", relation: "supported_by" as const },
  { src: "C2", dst: "P/paper.pdf#p3/t1", relation: "contradicted_by" as const },
  { src: "C3", dst: "P/code/run.py#L1-9", relation: "computed_from" as const },
  { src: "C3", dst: "A1", relation: "depends_on" as const },
  { src: "A1", dst: "P/code/run.py#L1-9", relation: "computed_from" as const },
];
const g = { nodes, edges };

describe("impactedClaims", () => {
  it("finds every claim served by an evidence node", () => expect([...impactedClaims(g, "P/paper.pdf#p3/t1")].sort()).toEqual(["C1", "C2"]));
  it("walks through intermediate nodes", () => expect([...impactedClaims(g, "P/code/run.py#L1-9")].sort()).toEqual(["C3"]));
  it("includes a selected claim itself and handles cycles", () => {
    const cyc = { nodes: g.nodes, edges: [...edges, { src: "P/code/run.py#L1-9", dst: "A1", relation: "depends_on" as const }] };
    expect([...impactedClaims(cyc, "A1")]).toEqual(["C3"]);
    expect([...impactedClaims(g, "C1")]).toEqual(["C1"]);
  });
  it("is empty for an unconnected node and for an empty graph", () => {
    expect(impactedClaims({ nodes, edges: [] }, "A1").size).toBe(0);
    expect(impactedClaims({ nodes: [], edges: [] }, "x").size).toBe(0);
  });
});

describe("looksLikeLocator", () => {
  it("accepts canonical locators only", () => {
    expect(looksLikeLocator("I09-1/data/results.csv#r5/score")).toBe(true);
    expect(looksLikeLocator("I02-1/paper.pdf#p3/table/T1")).toBe(true);
    expect(looksLikeLocator("C1")).toBe(false);
    expect(looksLikeLocator("check:K-R02")).toBe(false);
    expect(looksLikeLocator("a b/c#d")).toBe(false);
  });
});

describe("layoutGraph", () => {
  it("puts claims and evidence in separate columns, evidence ordered by the claims it serves", () => {
    const p = Object.fromEntries(layoutGraph(g).map((x) => [x.node_id, x]));
    expect(p.C1.x).toBe(0);
    expect(p.C3.y).toBe(192);
    expect(p["P/paper.pdf#p3/t1"].x).toBeGreaterThan(0);
    expect(p["P/paper.pdf#p3/t1"].y).toBeLessThan(p["P/code/run.py#L1-9"].y);
  });
  it("is deterministic and puts unconnected evidence last", () => {
    const withLoose = { nodes: [{ node_id: "X", node_type: "check" as const, label: "x" }, ...nodes], edges };
    const a = layoutGraph(withLoose);
    expect(layoutGraph(withLoose)).toEqual(a);
    const ev = a.filter((n) => n.x > 0).sort((m, n) => m.y - n.y);
    expect(ev[ev.length - 1].node_id).toBe("X");
  });
  it("handles a graph with no edges", () => expect(layoutGraph({ nodes: nodes.slice(0, 2), edges: [] })).toHaveLength(2));
});

describe("nodeStatus and citationForNode", () => {
  it("ranks contradiction over support", () => {
    expect(nodeStatus(g, "P/paper.pdf#p3/t1")).toBe("contradicted");
    expect(nodeStatus(g, "C1")).toBe("supported");
    expect(nodeStatus(g, "A1")).toBe("linked");
    expect(nodeStatus({ nodes, edges: [] }, "A1")).toBe("isolated");
  });
  it("creates a citation with a role only for locator-like ids", () => {
    expect(citationForNode(g, nodes[3])).toEqual({ locator: "P/paper.pdf#p3/t1", role: "supports", label: "Table 1" });
    expect(citationForNode(g, nodes[5])).toBeNull();
  });
});
