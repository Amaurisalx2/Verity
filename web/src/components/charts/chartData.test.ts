import { describe, expect, it } from "vitest";
import type { Coverage } from "../../api/types";
import { countRecommendations, coverageData, coverageSentence, orderedCounts, VERDICT_ORDER } from "./chartData";

const cov: Coverage = {
  claims_total: 8, claims_independently_verified: 3, claims_text_only: 4, claims_not_assessable: 1,
  stat_reports_parsed: 5, stat_reports_checked: 2, data_targets_planned: 0, data_targets_recomputed: 0,
  scripts_total: 2, scripts_run: 1, scripts_failed_to_run: 1,
};

describe("chart data", () => {
  it("orders known keys canonically, keeps zeros and appends unknown keys", () => {
    expect(orderedCounts({ "Not supported": 2, Odd: 1 }, VERDICT_ORDER)).toEqual([
      { name: "Supported", value: 0 }, { name: "Partially supported", value: 0 },
      { name: "Not supported", value: 2 }, { name: "Cannot be assessed", value: 0 }, { name: "Odd", value: 1 },
    ]);
  });
  it("states the coverage ratio with its counts", () => {
    expect(coverageSentence(cov)).toBe("3 of 8 claims independently verified (38%)");
    expect(coverageSentence({ ...cov, claims_total: 0, claims_independently_verified: 0 })).toBe("0 of 0 claims independently verified (0%)");
  });
  it("labels coverage bars as n of total", () => {
    const d = coverageData(cov);
    expect(d[0]).toMatchObject({ value: 3, total: 8, label: "3 of 8" });
    expect(d[3].label).toBe("2 of 5");
    expect(d[4].label).toBe("0 of 0");
  });
  it("counts recommendations", () => {
    expect(countRecommendations([{ recommendation: "Reject" }, { recommendation: "Reject" }, { recommendation: "Accept" }])).toEqual({ Reject: 2, Accept: 1 });
  });
});
