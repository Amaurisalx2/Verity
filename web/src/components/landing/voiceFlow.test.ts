import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/client";
import { transcribeRecording } from "./voiceFlow";

const blob = new Blob(["x"]);
const base = { blob, serverStt: true as boolean | undefined, browserText: "" };

describe("transcribeRecording", () => {
  it("uses the server transcript when there is one", async () => {
    const transcribe = vi.fn().mockResolvedValue({ text: " check table 2 " });
    expect(await transcribeRecording({ ...base, investigationId: "i1", transcribe, browserText: "ignored" })).toEqual({ text: "check table 2", via: "server", message: null });
    expect(transcribe).toHaveBeenCalledWith(blob, "i1");
  });
  it("falls back to browser text on 503", async () => {
    const transcribe = vi.fn().mockRejectedValue(new ApiError(503, "no stt"));
    expect(await transcribeRecording({ ...base, transcribe, browserText: "hello there" })).toMatchObject({ text: "hello there", via: "browser" });
  });
  it("says voice is unavailable on 503 with no browser text", async () => {
    const transcribe = vi.fn().mockRejectedValue(new ApiError(503, "no stt"));
    const r = await transcribeRecording({ ...base, transcribe });
    expect(r.via).toBe("none");
    expect(r.message).toMatch(/type the instruction/);
  });
  it("skips the server when it is known not to be configured", async () => {
    const transcribe = vi.fn();
    expect(await transcribeRecording({ ...base, serverStt: false, transcribe, browserText: "spoken" })).toMatchObject({ via: "browser" });
    expect(transcribe).not.toHaveBeenCalled();
  });
  it("reports other failures and an empty transcript honestly", async () => {
    const r1 = await transcribeRecording({ ...base, transcribe: vi.fn().mockRejectedValue(new ApiError(500, "boom")) });
    expect(r1.message).toMatch(/Transcription failed: boom/);
    const r2 = await transcribeRecording({ ...base, transcribe: vi.fn().mockResolvedValue({ text: "  " }) });
    expect(r2.message).toMatch(/No speech/);
  });
  it("lets an auth failure surface so the token field can open", async () => {
    await expect(transcribeRecording({ ...base, transcribe: vi.fn().mockRejectedValue(new ApiError(401, "no")) })).rejects.toBeInstanceOf(ApiError);
  });
});
