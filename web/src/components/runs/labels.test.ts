import { describe, expect, it } from "vitest";
import { confidenceText, parsePaperList, recommendationBadge } from "./labels";

describe("labels", () => {
  it("splits paper ids on commas, whitespace and semicolons", () => {
    expect(parsePaperList(" P01, P02;P03\nI02-1 ,, ")).toEqual(["P01", "P02", "P03", "I02-1"]);
    expect(parsePaperList("")).toEqual([]);
  });
  it("words confidence as a level", () => {
    expect(confidenceText("high")).toBe("High confidence");
    expect(confidenceText(null)).toBe("confidence not available");
  });
  it("gives every recommendation an icon and unknown ones a neutral tone", () => {
    expect(recommendationBadge("Reject")).toEqual({ tone: "bad", icon: "✖" });
    expect(recommendationBadge("Cannot be determined").tone).toBe("neutral");
  });
});
