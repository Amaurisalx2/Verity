import type { InvestigationFile } from "@/api/types";

export type FileStatus = InvestigationFile["status"];
export type StatusTone = "ok" | "warn" | "bad" | "neutral";

/** Icon name is resolved by the table; colour is always paired with the icon and this label. */
export const FILE_STATUS: Record<FileStatus, { label: string; tone: StatusTone; icon: "check" | "alert" | "ban" | "help" }> = {
  accepted: { label: "Accepted", tone: "ok", icon: "check" },
  unreadable: { label: "Unreadable", tone: "bad", icon: "alert" },
  unsupported: { label: "Unsupported", tone: "bad", icon: "ban" },
  unassigned: { label: "Needs a paper", tone: "warn", icon: "help" },
};

const KIND_LABELS: Record<string, string> = {
  paper_pdf: "Paper (PDF)", supp_pdf: "Supplement (PDF)", data: "Data", code: "Code", environment: "Environment",
  readme: "README", archive: "Archive", other: "Other",
};
export const kindLabel = (kind: string) => KIND_LABELS[kind] ?? kind;

export function formatSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0)} MB`;
}

/** What the table says about a file beyond its status: the probe detail or the reason, falling back to a plain statement. */
export function fileNote(f: InvestigationFile): string {
  if (f.detail.trim()) return f.detail.trim();
  if (f.status === "accepted") return "";
  return FILE_STATUS[f.status].label;
}

/** The paper(s) a file counts for. Archives that were unpacked carry their paper names only in the backend's detail text. */
export function archivePapers(detail: string): string[] {
  const m = /paper\(s\):\s*(.+)$/.exec(detail);
  return m ? m[1].split(",").map((s) => s.trim()).filter(Boolean) : [];
}

/** Paper ids that exist so far (accepted papers, including those unpacked from an archive), in upload order. */
export function knownPapers(files: InvestigationFile[]): string[] {
  const ids: string[] = [];
  for (const f of files) {
    if (f.role !== "paper" || f.status !== "accepted") continue;
    const found = f.paper_id ? [f.paper_id] : archivePapers(f.detail);
    for (const id of found) if (!ids.includes(id)) ids.push(id);
  }
  return ids;
}

export const isCodeFile = (f: InvestigationFile) =>
  f.status !== "unsupported" && f.status !== "unreadable" && (f.kind === "code" || f.kind === "archive");

export const includesCode = (files: InvestigationFile[]) => files.some(isCodeFile);

/** Why Start is unavailable, or null when it can proceed. */
export function startBlockReason(files: InvestigationFile[], s: { uploading?: boolean; busy?: boolean; recording?: boolean; transcribing?: boolean } = {}): string | null {
  if (s.uploading) return "Files are still uploading.";
  if (s.recording) return "Stop the recording before starting.";
  if (s.transcribing) return "Waiting for the transcript.";
  if (s.busy) return "Starting the investigation.";
  if (!files.some((f) => f.role === "paper" && f.status === "accepted")) {
    return files.length ? "No paper could be read yet. Add a readable PDF (or an archive of papers) to begin." : "Add at least one paper to begin.";
  }
  const n = files.filter((f) => f.status === "unassigned").length;
  if (n) return `${n} supplementary file${n === 1 ? " needs" : "s need"} a paper. Choose one for each below.`;
  return null;
}

/** An instruction is "voice" only when a spoken transcript produced it and some text is left to send. */
export function instructionSource(voiceUsed: boolean, text: string): "voice" | "text" {
  return voiceUsed && text.trim() ? "voice" : "text";
}

export function startBody(o: { instruction: string; voiceUsed: boolean; noLlm: boolean; noCode: boolean; hasCode: boolean }) {
  return {
    instruction: o.instruction.trim(),
    instruction_source: instructionSource(o.voiceUsed, o.instruction),
    no_llm: o.noLlm,
    no_code: o.hasCode ? o.noCode : false,
  };
}

/** True when no model provider key is configured on the server. */
export const noModelKeys = (keys: Record<string, boolean>) => !Object.values(keys).some(Boolean);
