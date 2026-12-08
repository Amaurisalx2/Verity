import { describe, expect, it } from "vitest";
import type { Relation } from "../../api/types";
import {
  conflictGroups, connectedClusters, directionFor, layoutClusters, paperLocatorPath, sharedEdges, splitLocators,
} from "./collectionLogic";

const loc = (paper_id: string, canonical: string) => ({ locator: { paper_id, canonical } as Relation["citations"][0]["locator"], role: "context" as const });
const rel = (p: Partial<Relation>): Relation => ({
  relation_id: "R-1", type: "identical_data", paper_ids: [], claim_ids: [], citations: [], method: "hash", confidence: "high", explanation: "", ...p,
});

describe("splitLocators", () => {
  it("finds locators between sentences and keeps trailing punctuation as text", () => {
    const t = "Sources: S13a/paper.pdf#p1/abstract/para1; I02-1/data/results.csv#r1/participant_id.";
    expect(splitLocators(t)).toEqual([
      { text: "Sources: " }, { locator: "S13a/paper.pdf#p1/abstract/para1" }, { text: "; " },
      { locator: "I02-1/data/results.csv#r1/participant_id" }, { text: "." },
    ]);
  });
  it("does not treat plain paths without a hash as locators", () => {
    expect(splitLocators("data/results.csv / data/results.csv")).toEqual([{ text: "data/results.csv / data/results.csv" }]);
  });
  it("returns the text unchanged when no locator is present", () => {
    expect(splitLocators("nothing here")).toEqual([{ text: "nothing here" }]);
  });
});

describe("paperLocatorPath", () => {
  it("encodes the locator and routes to its paper", () => {
    expect(paperLocatorPath("run 1", "P01/paper.pdf#p1/a")).toBe("/run/run%201/paper/P01?locator=P01%2Fpaper.pdf%23p1%2Fa");
  });
});

describe("directionFor", () => {
  const ex = "S13a:C01 and S13b:C01 differ: S13a:C01 reports a higher outcome, reported as significant; S13b:C01 reports a lower outcome. No documented difference.";
  it("extracts the sentence about one claim", () => {
    expect(directionFor(ex, "S13a:C01")).toBe("a higher outcome, reported as significant");
    expect(directionFor(ex, "S13b:C01")).toBe("a lower outcome");
    expect(directionFor(ex, "X:C9")).toBeNull();
  });
});

describe("conflictGroups", () => {
  it("builds one side per paper with its claims, locators and direction", () => {
    const r = rel({
      type: "conflict", paper_ids: ["A", "B"], claim_ids: ["A:C01", "B:C02"],
      explanation: "A:C01 reports up; B:C02 reports down.",
      citations: [loc("A", "A/p.pdf#p1/x"), loc("B", "B/p.pdf#p1/y"), loc("A", "A/p.pdf#p1/x")],
    });
    const [g] = conflictGroups([r, rel({ type: "identical_data" })]);
    expect(g.sides.map((s) => s.paper_id)).toEqual(["A", "B"]);
    expect(g.sides[0]).toMatchObject({ claim_ids: ["A:C01"], locators: ["A/p.pdf#p1/x"], directions: [{ claim_id: "A:C01", text: "up" }] });
    expect(g.sides[1].directions[0].text).toBe("down");
  });
});

describe("clusters", () => {
  const rels = [
    rel({ relation_id: "R1", paper_ids: ["A", "B"] }),
    rel({ relation_id: "R2", type: "overlapping_data", paper_ids: ["B", "A"] }),
    rel({ relation_id: "R3", paper_ids: ["C", "D"] }),
    rel({ relation_id: "R4", type: "conflict", paper_ids: ["A", "E"] }),
  ];
  it("merges relations of one pair into one edge and ignores non-shared types", () => {
    const edges = sharedEdges(rels);
    expect(edges).toHaveLength(2);
    expect(edges[0]).toMatchObject({ a: "A", b: "B", types: ["identical_data", "overlapping_data"], relation_ids: ["R1", "R2"] });
  });
  it("finds connected components, biggest first", () => {
    expect(connectedClusters(sharedEdges([...rels, rel({ paper_ids: ["B", "F"] })]))).toEqual([["A", "B", "F"], ["C", "D"]]);
  });
  it("lays clusters out without overlapping nodes and keeps edges attached to their nodes", () => {
    const l = layoutClusters(rels);
    expect(l.nodes).toHaveLength(4);
    const keys = new Set(l.nodes.map((n) => `${n.x},${n.y}`));
    expect(keys.size).toBe(4);
    const a = l.nodes.find((n) => n.id === "A")!;
    expect(l.edges[0]).toMatchObject({ ax: a.x, ay: a.y });
    expect(l.nodes.every((n) => n.x >= 0 && n.x <= l.width && n.y >= 0 && n.y <= l.height)).toBe(true);
  });
});
