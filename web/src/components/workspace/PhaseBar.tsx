import { useRef } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { currentPhase, type InvestigationViewState } from "@/state/investigation";
import { cn } from "@/lib/utils";
import { StatusIcon, TONE_TEXT } from "./icons";
import { PHASE_STATUS_VIEW, phaseSteps } from "./present";

const DURATION = 0.45;

/**
 * The three phases. Every state comes from `currentPhase`; the fill and the banner animate only when that value changes
 * (a re-render with the same phase does nothing), in under 600 ms, and not at all with reduced motion.
 */
export function PhaseBar({ state }: { state: InvestigationViewState }) {
  const reduce = useReducedMotion();
  const firstPhase = useRef(currentPhase(state));
  const steps = phaseSteps(state);
  const phase = currentPhase(state);
  const done = steps.filter((s) => s.status === "done").length;
  const active = steps.findIndex((s) => s.status === "active" || s.status === "stopped");
  const fill = ((done + (active >= 0 ? 0.5 : 0)) / steps.length) * 100;
  const dur = reduce ? 0 : DURATION;
  const current = steps.find((s) => s.status === "active" || s.status === "stopped");
  const banner = phase === "complete" ? "All phases complete" : current ? `${current.status === "stopped" ? "Stopped during" : "Now"}: ${current.label}` : null;

  return (
    <section aria-label="Investigation phases" className="w-full">
      <ol className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {steps.map((step, i) => {
          const view = PHASE_STATUS_VIEW[step.status];
          return (
            <li key={step.key} aria-current={step.status === "active" ? "step" : undefined}
              className={cn("relative overflow-hidden rounded-lg border bg-card/70 p-3",
                step.status === "active" ? "border-primary/70" : step.status === "stopped" ? "border-[#ff7a85]/60" : "border-border")}>
              {step.status === "active" && phase !== firstPhase.current ? (
                <motion.span key={`${step.key}-flash`} aria-hidden className="pointer-events-none absolute inset-0 bg-primary/15"
                  initial={reduce ? false : { opacity: 1 }} animate={{ opacity: 0 }} transition={{ duration: dur }} />
              ) : null}
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-semibold">{i + 1}. {step.label}</span>
                <span className={cn("inline-flex items-center gap-1 text-xs font-semibold", TONE_TEXT[view.tone])}>
                  <StatusIcon icon={view.icon} />
                  {view.label}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{step.description}</p>
            </li>
          );
        })}
      </ol>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-border" role="progressbar" aria-label="Phases completed"
        aria-valuemin={0} aria-valuemax={steps.length} aria-valuenow={done} aria-valuetext={`${done} of ${steps.length} phases done`}>
        <motion.div className="h-full rounded-full bg-primary" initial={false} animate={{ width: `${fill}%` }} transition={{ duration: dur, ease: "easeOut" }} />
      </div>
      <div className="mt-2 h-6 text-center text-sm font-medium" aria-live="polite">
        <AnimatePresence mode="wait" initial={false}>
          {banner ? (
            <motion.span key={phase} initial={reduce ? false : { opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
              transition={{ duration: reduce ? 0 : 0.25 }} className="inline-block text-primary">
              {banner}
            </motion.span>
          ) : null}
        </AnimatePresence>
      </div>
    </section>
  );
}
