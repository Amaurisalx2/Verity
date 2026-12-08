import { describe, expect, it } from "vitest";
import { collectTranscript } from "./useSpeechRecognition";
import { statusForError } from "./useVoiceRecorder";

describe("collectTranscript", () => {
  it("separates settled text from the interim tail", () => {
    const r = [{ isFinal: true, 0: { transcript: "check the " } }, { isFinal: true, 0: { transcript: "main result" } }, { isFinal: false, 0: { transcript: " and tab" } }];
    expect(collectTranscript(r)).toEqual({ final: "check the main result", interim: "and tab" });
  });
});

describe("statusForError", () => {
  it("maps microphone failures to user-facing states", () => {
    expect(statusForError({ name: "NotAllowedError" })).toBe("denied");
    expect(statusForError({ name: "NotFoundError" })).toBe("no-microphone");
    expect(statusForError(new Error("x"))).toBe("error");
  });
});
