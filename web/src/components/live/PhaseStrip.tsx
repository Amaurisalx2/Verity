import { Fragment } from "react";
import { AlertTriangle, Check, ChevronRight, FileCheck2, FileText, Loader2, MessageSquareText, Search, ShieldCheck, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import type { StripItem, StripKey } from "./liveModel";

const ICON: Record<StripKey, LucideIcon> = {
  upload: FileText, instruction: MessageSquareText, investigation: Search, verification: ShieldCheck, dossier: FileCheck2,
};
const STATE = {
  pending: { label: "Up next", box: "border-border text-muted-foreground opacity-70", num: "border-border text-muted-foreground" },
  active: { label: "Now", box: "border-primary bg-primary/15 text-foreground shadow-[0_0_0_3px_rgba(106,169,255,0.15)]", num: "border-primary bg-primary text-primary-foreground" },
  done: { label: "Done", box: "border-[#4ade80]/40 text-foreground", num: "border-[#4ade80]/60 bg-[#4ade80]/15 text-[#4ade80]" },
  stopped: { label: "Stopped", box: "border-[#ff7a85]/60 bg-[#ff7a85]/10 text-foreground", num: "border-[#ff7a85]/70 text-[#ff7a85]" },
};

/**
 * The path of the process, left to right, with arrows between the steps: finished steps are ticked, the step being worked on
 * is highlighted and labelled "Now", and the steps still to come are dimmed and labelled "Up next". State is always an icon
 * and a word, never colour alone.
 */
export function PhaseStrip({ items, className, dense }: { items: StripItem[]; className?: string; /** narrow columns: steps stacked as icon over label */ dense?: boolean }) {
  return (
    <ol aria-label="The path of the review, step by step" className={cn("m-0 flex list-none items-stretch justify-center p-0", dense ? "w-full gap-0" : "flex-wrap gap-y-2", className)}>
      {items.map((it, i) => {
        const Icon = ICON[it.key];
        const st = STATE[it.state];
        const Mark = it.state === "done" ? Check : it.state === "active" ? Loader2 : it.state === "stopped" ? AlertTriangle : null;
        return (
          <Fragment key={it.key}>
            {i > 0 ? (
              <li aria-hidden="true" className={cn("flex items-center", dense ? "px-0" : "px-1")}>
                <ChevronRight size={dense ? 14 : 18} className={cn(items[i - 1].state === "done" ? "text-[#4ade80]" : "text-muted-foreground")} />
              </li>
            ) : null}
            <li aria-current={it.state === "active" ? "step" : undefined} data-state={it.state}
              className={cn("rounded-lg border bg-card/60 transition-colors", dense ? "flex min-w-0 flex-1 flex-col items-center gap-1 px-1.5 py-2 text-center" : "flex items-center gap-2 px-3 py-2", st.box)}>
              <span className={cn("flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-xs font-bold", st.num)}>
                {Mark ? <Mark aria-hidden size={13} className={cn(it.state === "active" && "motion-safe:animate-spin")} /> : i + 1}
              </span>
              <span className={cn("flex flex-col leading-tight", dense && "items-center")}>
                <span className={cn("flex items-center gap-1.5 text-xs font-semibold", dense && "flex-col gap-0.5")}>
                  <Icon aria-hidden size={13} />
                  {it.label}
                </span>
                <span className="text-[11px] text-muted-foreground">{st.label}</span>
              </span>
            </li>
          </Fragment>
        );
      })}
    </ol>
  );
}
