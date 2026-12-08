import { describe, expect, it } from "vitest";
import { formatWhen, healthFacts, instructionOf, isEmptyDraft } from "./InvestigationsPage";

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

describe("server status line", () => {
  const base = { status: "ok" as const, models: {}, runs_dir: "r", sandbox_usable: true, sandbox_reason: "ok", stt_configured: false, auth_required: false };
  it("says what is and is not available for a real test", () => {
    const f = healthFacts({ ...base, keys_present: { A: true, B: false } });
    expect(f.map((x) => [x.label, x.ok, x.detail])).toEqual([["Model keys", false, "1 of 2 set"], ["Code sandbox", true, "ready"], ["Speech to text", false, "browser or typing"]]);
    expect(healthFacts({ ...base, keys_present: { A: true, B: true }, sandbox_usable: false, sandbox_reason: "docker missing", stt_configured: true }).map((x) => x.ok)).toEqual([true, false, true]);
  });
});
