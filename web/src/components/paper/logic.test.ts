import { describe, expect, it } from "vitest";
import type { Finding } from "../../api/types";
import {
  barWidth, compareIds, confidenceWithMethod, coverageHeadline, effectiveFilters, filterChecks, isReviewerVisible, kvRows,
  parsePaperUrl, sortFindings, tokenizeLocators, verdictRows, visibleFindings,
} from "./logic";

const f = (id: string, severity: Finding["severity"], class_: Finding["class_"] = "verified_discrepancy", status: Finding["status"] = "verified") =>
  ({ finding_id: id, severity, class_, status }) as Finding;

describe("ordering", () => {
  it("sorts ids naturally", () => {
    expect(["F-10", "F-2", "F-1"].sort(compareIds)).toEqual(["F-1", "F-2", "F-10"]);
  });
  it("sorts findings by severity then id", () => {
    const out = sortFindings([f("F-001", "low"), f("F-010", "critical"), f("F-002", "critical"), f("F-003", "info")]);
    expect(out.map((x) => x.finding_id)).toEqual(["F-002", "F-010", "F-001", "F-003"]);
  });
});

describe("reviewer view", () => {
  const all = [
    f("F-1", "high"),
    f("F-2", "info", "confirmation"),
    f("F-3", "info", "not_run"),
    f("F-4", "medium", "methodological_concern"),
    f("F-5", "low", "missing_information"),
    f("F-6", "high", "verified_discrepancy", "dropped"),
    f("F-7", "high", "verified_discrepancy", "unverified"),
  ];
  it("hides confirmations, not_run and non-verified findings", () => {
    expect(visibleFindings(all, "reviewer").map((x) => x.finding_id)).toEqual(["F-1", "F-4", "F-5"]);
    expect(isReviewerVisible(all[5])).toBe(false);
  });
  it("auditor sees everything", () => {
    expect(visibleFindings(all, "auditor")).toHaveLength(7);
  });
  it("drops filters that the reviewer view cannot show", () => {
    const filt = { severity: "high", class_: "confirmation", claim_id: "C01", status: "dropped" };
    expect(effectiveFilters(filt, "reviewer")).toEqual({ severity: "high", class_: "", claim_id: "C01", status: "" });
    expect(effectiveFilters(filt, "auditor")).toEqual(filt);
  });
});

describe("locator tokens", () => {
  it("splits summary text and trims sentence punctuation", () => {
    const t = tokenizeLocators("It claims X (I02-1/paper.pdf#p1/abstract/para1). See P01/paper.pdf#p2/s2.1/para3, and I09-1/code/a.py#L1-29.");
    expect(t.filter((x) => x.kind === "locator").map((x) => (x.kind === "locator" ? x.locator : ""))).toEqual([
      "I02-1/paper.pdf#p1/abstract/para1",
      "P01/paper.pdf#p2/s2.1/para3",
      "I09-1/code/a.py#L1-29",
    ]);
    expect(t.map((x) => (x.kind === "text" ? x.text : "")).join("")).toBe("It claims X (). See , and .");
  });
  it("leaves ordinary slashes alone", () => {
    expect(tokenizeLocators("and/or 5/10 p < .05")).toEqual([{ kind: "text", text: "and/or 5/10 p < .05" }]);
  });
});

describe("labels and numbers", () => {
  it("shows confidence with method and never a percentage", () => {
    expect(confidenceWithMethod({ confidence: "high", verification_method: "code_recompute" })).toBe("High (Recomputed by code)");
    expect(confidenceWithMethod({ confidence: "low", verification_method: "none" })).toBe("Not independently verified");
  });
  it("coverage headline carries counts", () => {
    expect(coverageHeadline({ claims_total: 5, claims_independently_verified: 1 } as never)).toBe("1 of 5 claims independently verified (ratio 0.20)");
    expect(coverageHeadline({ claims_total: 0, claims_independently_verified: 0 } as never)).toContain("0 of 0");
  });
  it("orders verdict rows and keeps unknown keys", () => {
    expect(verdictRows({ "Not supported": 2, Supported: 1, Odd: 1 }).map((r) => [r.label, r.value])).toEqual([
      ["Supported", 1], ["Partially supported", 0], ["Not supported", 2], ["Cannot be assessed", 0], ["Odd", 1],
    ]);
  });
  it("clamps bar width", () => {
    expect(barWidth(1, 4)).toBe(25);
    expect(barWidth(5, 4)).toBe(100);
    expect(barWidth(3, 0)).toBe(0);
  });
});

describe("kvRows", () => {
  it("flattens nested inputs", () => {
    expect(kvRows({ p: "p = .028", evidence: [{ locator: "x", values: { df: 58 } }], range: [1, 2], none: null })).toEqual([
      { key: "p", value: "p = .028" },
      { key: "evidence[0].locator", value: "x" },
      { key: "evidence[0].values.df", value: "58" },
      { key: "range", value: "1, 2" },
      { key: "none", value: "none" },
    ]);
    expect(kvRows(null)).toEqual([]);
  });
});

describe("checks and url", () => {
  it("filters checks by outcome and sorts by id", () => {
    const cs = [{ check_id: "K-10", outcome: "pass" }, { check_id: "K-2", outcome: "fail" }, { check_id: "K-1", outcome: "pass" }] as never[];
    expect(filterChecks(cs, "pass").map((c: { check_id: string }) => c.check_id)).toEqual(["K-1", "K-10"]);
    expect(filterChecks(cs, "")).toHaveLength(3);
  });
  it("reads tab, finding and locator from the URL", () => {
    expect(parsePaperUrl("", "")).toEqual({ tab: "dossier", findingId: null, locator: null });
    expect(parsePaperUrl("?locator=P1%2Fpaper.pdf%23p1", "#finding-F-003")).toEqual({ tab: "findings", findingId: "F-003", locator: "P1/paper.pdf#p1" });
    expect(parsePaperUrl("?tab=checks&finding=F-1", "").tab).toBe("checks");
    expect(parsePaperUrl("?tab=bogus", "").tab).toBe("dossier");
  });
});
