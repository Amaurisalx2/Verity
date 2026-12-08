import { useEffect, useRef } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { AlertTriangle, Check, Loader2, Minus } from "lucide-react";
import { Progress } from "@/components/ui/progress";
import { AGENTS } from "@/state/investigation";
import { cn } from "@/lib/utils";
import type { LiveStep, StepState } from "./liveModel";

const MARK: Record<StepState, { icon: typeof Check; label: string; ring: string; text: string }> = {
  done: { icon: Check, label: "Done", ring: "border-[#4ade80]/60 bg-[#4ade80]/15", text: "text-[#4ade80]" },
  active: { icon: Loader2, label: "In progress", ring: "border-primary bg-primary/20", text: "text-primary" },
  error: { icon: AlertTriangle, label: "Problem", ring: "border-[#ff7a85]/70 bg-[#ff7a85]/15", text: "text-[#ff7a85]" },
  skipped: { icon: Minus, label: "Not run", ring: "border-border bg-card", text: "text-muted-foreground" },
};

/**
 * A column that slides in and lists, as a vertical path, what has happened and what is happening now, with a progress bar
 * beneath it. The steps and the progress are computed by the caller from real state; this component only draws them.
 */
export function LiveActivity({ steps, progress, className }: { steps: LiveStep[]; progress: { value: number; label: string }; className?: string }) {
  const reduce = useReducedMotion();
  const end = useRef<HTMLLIElement | null>(null);
  useEffect(() => { end.current?.scrollIntoView?.({ block: "nearest", behavior: reduce ? "auto" : "smooth" }); }, [steps.length, reduce]);
  const busy = steps.some((s) => s.state === "active");
  return (
    <motion.aside
      aria-label="Live activity" initial={reduce ? false : { opacity: 0, x: 48 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: reduce ? 0 : 0.4, ease: "easeOut" }}
      className={cn("flex min-h-0 flex-col rounded-xl border border-border bg-card/80 backdrop-blur", className)}>
      <header className="flex items-center gap-2 border-b border-border px-4 py-3">
        <span aria-hidden className={cn("h-2 w-2 rounded-full", busy ? "bg-primary motion-safe:animate-pulse" : "bg-muted-foreground")} />
        <h2 className="m-0 text-sm font-semibold">Live Activity</h2>
        <span className="ml-auto text-xs text-muted-foreground">{busy ? "Working" : "Idle"}</span>
      </header>
      <ol aria-live="polite" aria-label="What is happening, in order" className="m-0 min-h-0 flex-1 list-none overflow-y-auto px-4 py-3">
        <AnimatePresence initial={false}>
          {steps.map((s, i) => {
            const m = MARK[s.state];
            const Icon = m.icon;
            const accent = s.agent ? AGENTS[s.agent].accent : undefined;
            return (
              <motion.li key={s.id} ref={i === steps.length - 1 ? end : undefined} data-state={s.state} layout="position"
                initial={reduce ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduce ? 0 : 0.25 }}
                className="relative flex gap-3 pb-4 last:pb-0">
                {i < steps.length - 1 ? <span aria-hidden className="absolute left-[11px] top-6 h-[calc(100%-1.25rem)] w-px bg-border" /> : null}
                <span className={cn("relative z-10 mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border", m.ring, m.text)} style={accent && s.state === "active" ? { borderColor: accent } : undefined}>
                  <Icon aria-hidden size={13} className={cn(s.state === "active" && "motion-safe:animate-spin")} />
                </span>
                <span className="min-w-0 text-sm">
                  <span className="block font-medium">{s.text}</span>
                  <span className={cn("block text-xs", m.text)}>{m.label}{s.detail ? <span className="text-muted-foreground">: {s.detail}</span> : null}</span>
                </span>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ol>
      <footer className="border-t border-border px-4 py-3">
        <div className="mb-1.5 flex items-center justify-between text-xs text-muted-foreground">
          <span>{progress.label}</span>
          <span className="font-semibold text-foreground">{progress.value}%</span>
        </div>
        <Progress value={progress.value} aria-label="Progress" />
      </footer>
    </motion.aside>
  );
}
