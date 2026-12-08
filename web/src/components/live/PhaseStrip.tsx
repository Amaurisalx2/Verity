import { AlertTriangle, Check, FileCheck2, FileText, Loader2, MessageSquareText, Search, ShieldCheck, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { StripItem, StripKey } from "./liveModel";

const ICON: Record<StripKey, LucideIcon> = {
  upload: FileText, instruction: MessageSquareText, investigation: Search, verification: ShieldCheck, dossier: FileCheck2,
};
const STATE = {
  pending: { label: "Pending", cls: "border-border text-muted-foreground" },
  active: { label: "In progress", cls: "border-primary bg-primary/10 text-foreground" },
  done: { label: "Done", cls: "border-[#4ade80]/40 text-foreground" },
  stopped: { label: "Stopped", cls: "border-[#ff7a85]/60 bg-[#ff7a85]/10 text-foreground" },
};

/** Small boxes with an icon and a label that say where in the process we are. State is never conveyed by colour alone. */
export function PhaseStrip({ items, className }: { items: StripItem[]; className?: string }) {
  return (
    <ol aria-label="Process phases" className={cn("m-0 flex list-none flex-wrap justify-center gap-2 p-0", className)}>
      {items.map((it) => {
        const Icon = ICON[it.key];
        const st = STATE[it.state];
        const Mark = it.state === "done" ? Check : it.state === "active" ? Loader2 : it.state === "stopped" ? AlertTriangle : null;
        return (
          <li key={it.key} aria-current={it.state === "active" ? "step" : undefined} data-state={it.state}
            className={cn("flex items-center gap-1.5 rounded-lg border bg-card/60 px-2.5 py-1.5 text-xs font-medium transition-colors", st.cls)}>
            <Icon aria-hidden size={14} />
            <span>{it.label}</span>
            {Mark ? <Mark aria-hidden size={12} className={cn(it.state === "active" && "motion-safe:animate-spin", it.state === "done" && "text-[#4ade80]")} /> : null}
            <span className="sr-only">{st.label}</span>
          </li>
        );
      })}
    </ol>
  );
}
