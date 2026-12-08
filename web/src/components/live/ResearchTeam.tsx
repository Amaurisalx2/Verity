import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { AlertTriangle, Check, Hourglass, Loader2, OctagonX } from "lucide-react";
import type { AgentKey } from "@/state/investigation";
import { cn } from "@/lib/utils";
import type { MemberState, TeamMember } from "./liveModel";

const MARK: Record<MemberState, { icon: typeof Check; label: string; tone: string }> = {
  working: { icon: Loader2, label: "Working", tone: "text-primary" },
  waiting: { icon: Hourglass, label: "Waiting", tone: "text-[#f5b84a]" },
  done: { icon: Check, label: "Done", tone: "text-[#4ade80]" },
  failed: { icon: AlertTriangle, label: "Failed", tone: "text-[#ff7a85]" },
  stopped: { icon: OctagonX, label: "Stopped", tone: "text-[#f5b84a]" },
};

/** The agents that are in use, appearing one by one as they start. Each opens its details. */
export function ResearchTeam({ members, unused, onSelect, selected }: {
  members: TeamMember[]; unused: { agent: AgentKey; name: string; reason: string }[]; onSelect: (a: AgentKey) => void; selected: AgentKey | null;
}) {
  const reduce = useReducedMotion();
  return (
    <section aria-label="Research Team" className="flex min-h-0 flex-col gap-3">
      <h2 className="m-0 text-sm font-semibold uppercase tracking-wide text-muted-foreground">Research Team</h2>
      {members.length === 0 ? <p className="m-0 text-sm text-muted-foreground">Agents appear here as they are put to work.</p> : null}
      <ul aria-label="Agents at work" className="m-0 flex list-none flex-col gap-3 p-0">
        <AnimatePresence initial={false}>
          {members.map((m) => {
            const mark = MARK[m.state];
            const Icon = mark.icon;
            return (
              <motion.li key={m.agent} layout="position" initial={reduce ? false : { opacity: 0, x: -36 }} animate={{ opacity: 1, x: 0 }}
                transition={{ duration: reduce ? 0 : 0.4, ease: "easeOut" }}>
                <button type="button" onClick={() => onSelect(m.agent)} aria-haspopup="dialog" data-agent={m.agent} data-state={m.state}
                  aria-label={`${m.name}: ${m.action} ${mark.label}. Open details`}
                  className={cn("block w-full cursor-pointer rounded-lg border bg-card/70 py-2.5 pl-4 pr-3 text-left transition-colors hover:bg-card",
                    selected === m.agent ? "border-primary" : "border-border")}
                  style={{ boxShadow: `inset 3px 0 0 ${m.accent}` }}>
                  <span className="block text-sm font-semibold" style={{ color: m.accent }}>{m.name}</span>
                  <span className={cn("mt-0.5 flex items-center gap-1.5 text-sm", mark.tone)}>
                    <Icon aria-hidden size={14} className={cn(m.state === "working" && "motion-safe:animate-spin")} />
                    <span>{m.action}</span>
                    <span className="sr-only"> ({mark.label})</span>
                  </span>
                </button>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ul>
      {unused.length ? (
        <div className="text-xs text-muted-foreground">
          <p className="m-0 mb-1 font-medium">Did not run</p>
          <ul className="m-0 list-none space-y-0.5 p-0">{unused.map((u) => <li key={u.agent}>{u.name}: {u.reason}</li>)}</ul>
        </div>
      ) : null}
    </section>
  );
}
