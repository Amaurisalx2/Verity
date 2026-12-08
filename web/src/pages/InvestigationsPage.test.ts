import { describe, expect, it } from "vitest";
import { formatWhen, instructionOf, isEmptyDraft } from "./InvestigationsPage";

describe("investigation cards", () => {
  it("treats only a draft with no paper as an empty draft", () => {
    expect(isEmptyDraft({ status: "draft", papers: 0 })).toBe(true);
    expect(isEmptyDraft({ status: "draft", papers: 1 })).toBe(false);
    expect(isEmptyDraft({ status: "done", papers: 0 })).toBe(false);
  });
  it("shortens a long instruction and returns null when there is none", () => {
    expect(instructionOf({ options: {} })).toBeNull();
    expect(instructionOf({ options: { instruction: "  " } })).toBeNull();
    expect(instructionOf({ options: { instruction: "Check the statistics" } })).toBe("Check the statistics");
    const long = instructionOf({ options: { instruction: "x".repeat(300) } });
    expect(long).toHaveLength(138);
    expect(long?.endsWith("…")).toBe(true);
  });
  it("does not show 'Invalid Date' for a missing timestamp", () => {
    expect(formatWhen("")).toBe("Unknown date");
    expect(formatWhen("2026-12-08T10:00:00+00:00")).not.toBe("Unknown date");
  });
});
