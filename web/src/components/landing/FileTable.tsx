import { AlertTriangle, Ban, CheckCircle2, HelpCircle } from "lucide-react";
import type { InvestigationFile } from "@/api/types";
import { cn } from "@/lib/utils";
import { FILE_STATUS, fileNote, formatSize, kindLabel, type StatusTone } from "./files";

const ICONS = { check: CheckCircle2, alert: AlertTriangle, ban: Ban, help: HelpCircle };
const TONES: Record<StatusTone, string> = { ok: "text-[var(--v-ok)]", warn: "text-[var(--v-warn)]", bad: "text-[var(--v-bad)]", neutral: "text-muted-foreground" };

export function FileTable({ files, papers, assigning, onAssign }: {
  files: InvestigationFile[];
  papers: string[];
  assigning: string | null;
  onAssign: (fileId: string, paperId: string) => void;
}) {
  if (!files.length) return null;
  return (
    <div className="overflow-x-auto rounded-lg border border-border bg-card">
      <table className="w-full border-collapse bg-transparent text-left text-sm">
        <caption className="sr-only">Files added to this investigation</caption>
        <thead className="text-xs uppercase tracking-wide text-muted-foreground">
          <tr>
            {["File", "Type", "Size", "Status", "Detail", "Paper"].map((h) => (
              <th key={h} scope="col" className="border-0 bg-transparent px-3 py-2 font-medium">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {files.map((f) => {
            const s = FILE_STATUS[f.status];
            const Icon = ICONS[s.icon];
            return (
              <tr key={f.file_id} className="border-t border-border align-top">
                <th scope="row" className="max-w-[16rem] break-words border-0 bg-transparent px-3 py-2 font-normal">{f.name}</th>
                <td className="whitespace-nowrap border-0 px-3 py-2 text-muted-foreground">{kindLabel(f.kind)}</td>
                <td className="whitespace-nowrap border-0 px-3 py-2 text-muted-foreground">{formatSize(f.size)}</td>
                <td className="whitespace-nowrap border-0 px-3 py-2">
                  <span className={cn("inline-flex items-center gap-1.5", TONES[s.tone])}>
                    <Icon aria-hidden="true" className="h-4 w-4" />
                    <span>{s.label}</span>
                  </span>
                </td>
                <td className="border-0 px-3 py-2 text-muted-foreground">{fileNote(f)}</td>
                <td className="border-0 px-3 py-2">
                  {f.status === "unassigned" ? (
                    <select
                      aria-label={`Paper for ${f.name}`}
                      disabled={assigning === f.file_id || papers.length === 0}
                      defaultValue=""
                      onChange={(e) => e.target.value && onAssign(f.file_id, e.target.value)}
                      className="rounded-md border border-border bg-background px-2 py-1 text-sm text-foreground"
                    >
                      <option value="" disabled>Choose paper…</option>
                      {papers.map((p) => <option key={p} value={p}>{p}</option>)}
                    </select>
                  ) : f.role === "paper" ? (
                    <span className="text-muted-foreground">{f.paper_id ?? "(see detail)"}</span>
                  ) : (
                    <span>{f.paper_id ?? "—"}</span>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
