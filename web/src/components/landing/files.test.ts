import { describe, expect, it } from "vitest";
import type { InvestigationFile } from "@/api/types";
import { archivePapers, fileNote, formatSize, FILE_STATUS, includesCode, instructionSource, knownPapers, noModelKeys, startBlockReason, startBody } from "./files";

let n = 0;
const file = (o: Partial<InvestigationFile>): InvestigationFile => ({
  file_id: `f${++n}`, name: "x", paper_id: null, role: "supplement", size: 1, kind: "data", status: "accepted", detail: "", ...o,
});
const paper = (id: string, o: Partial<InvestigationFile> = {}) => file({ role: "paper", kind: "paper_pdf", paper_id: id, name: `${id}.pdf`, ...o });

describe("startBlockReason", () => {
  it("needs an accepted paper", () => {
    expect(startBlockReason([])).toMatch(/Add at least one paper/);
    expect(startBlockReason([paper("P1", { status: "unreadable" })])).toMatch(/No paper could be read/);
    expect(startBlockReason([file({ status: "accepted" })])).toMatch(/No paper could be read/);
  });
  it("is open with one accepted paper, even beside unsupported files", () => {
    expect(startBlockReason([paper("P1"), file({ status: "unsupported" })])).toBeNull();
  });
  it("counts unassigned files", () => {
    expect(startBlockReason([paper("P1"), paper("P2"), file({ status: "unassigned" })])).toMatch(/1 supplementary file needs a paper/);
    expect(startBlockReason([paper("P1"), file({ status: "unassigned" }), file({ status: "unassigned" })])).toMatch(/2 supplementary files need a paper/);
  });
  it("is blocked while uploading, recording, transcribing or starting, before anything else", () => {
    const ok = [paper("P1")];
    for (const k of ["uploading", "recording", "transcribing", "busy"] as const) expect(startBlockReason(ok, { [k]: true })).toBeTruthy();
    expect(startBlockReason([], { uploading: true })).toMatch(/uploading/);
  });
  it("accepts an unpacked archive as the paper source", () => {
    expect(startBlockReason([file({ role: "paper", kind: "archive", status: "accepted" })])).toBeNull();
  });
});

describe("file presentation", () => {
  it("gives every status an icon and a label", () => {
    for (const s of ["accepted", "unreadable", "unsupported", "unassigned"] as const) {
      expect(FILE_STATUS[s].label).toBeTruthy();
      expect(FILE_STATUS[s].icon).toBeTruthy();
    }
    expect(new Set(Object.values(FILE_STATUS).map((v) => v.label)).size).toBe(4);
  });
  it("shows the backend reason, or a plain fallback for problems", () => {
    expect(fileNote(file({ status: "unreadable", detail: "not a PDF " }))).toBe("not a PDF");
    expect(fileNote(file({ status: "unsupported" }))).toBe("Unsupported");
    expect(fileNote(file({ status: "accepted" }))).toBe("");
  });
  it("formats sizes", () => {
    expect(formatSize(512)).toBe("512 B");
    expect(formatSize(2048)).toBe("2.0 KB");
    expect(formatSize(300 * 1024)).toBe("300 KB");
    expect(formatSize(5 * 1024 * 1024)).toBe("5.0 MB");
  });
});

describe("papers and code", () => {
  it("lists papers from PDFs and unpacked archives without duplicates", () => {
    const zip = file({ role: "paper", kind: "archive", detail: "extracted 4 file(s) into 2 paper(s): P2, P3" });
    expect(archivePapers(zip.detail)).toEqual(["P2", "P3"]);
    expect(knownPapers([paper("P1"), zip, paper("P2"), paper("P9", { status: "unreadable" })])).toEqual(["P1", "P2", "P3"]);
  });
  it("detects code or archives, ignoring rejected files", () => {
    expect(includesCode([paper("P1"), file({ kind: "data" })])).toBe(false);
    expect(includesCode([file({ kind: "code" })])).toBe(true);
    expect(includesCode([file({ kind: "archive" })])).toBe(true);
    expect(includesCode([file({ kind: "code", status: "unsupported" })])).toBe(false);
  });
});

describe("instruction and options", () => {
  it("is voice only when a transcript produced text that is still there", () => {
    expect(instructionSource(true, "check table 2")).toBe("voice");
    expect(instructionSource(true, "   ")).toBe("text");
    expect(instructionSource(false, "check table 2")).toBe("text");
  });
  it("builds the start body, forcing no_code off when there is no code", () => {
    expect(startBody({ instruction: " hi ", voiceUsed: true, noLlm: true, noCode: true, hasCode: false }))
      .toEqual({ instruction: "hi", instruction_source: "voice", no_llm: true, no_code: false });
    expect(startBody({ instruction: "", voiceUsed: true, noLlm: false, noCode: true, hasCode: true }))
      .toEqual({ instruction: "", instruction_source: "text", no_llm: false, no_code: true });
  });
  it("detects a server with no model keys", () => {
    expect(noModelKeys({})).toBe(true);
    expect(noModelKeys({ a: false, b: false })).toBe(true);
    expect(noModelKeys({ a: false, b: true })).toBe(false);
  });
});
