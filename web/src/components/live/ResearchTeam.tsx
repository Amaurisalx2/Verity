import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { AlertTriangle, Check, Hourglass, Loader2, OctagonX, RefreshCw } from "lucide-react";
import type { AgentKey, FleetInstance, PlanRevision } from "@/state/investigation";
import { cn } from "@/lib/utils";
import type { FleetGroup, MemberState, TeamMember } from "./liveModel";

const FLEET_MARK: Record<FleetInstance["status"], { label: string; dot: string; tone: string }> = {
  working: { label: "working", dot: "bg-primary motion-safe:animate-pulse", tone: "text-primary" },
  done: { label: "done", dot: "bg-[#4ade80]", tone: "text-[#4ade80]" },
  failed: { label: "failed", dot: "bg-[#ff7a85]", tone: "text-[#ff7a85]" },
};

const MARK: Record<MemberState, { icon: typeof Check; label: string; tone: string }> = {
  working: { icon: Loader2, label: "Working", tone: "text-primary" },
  waiting: { icon: Hourglass, label: "Waiting", tone: "text-[#f5b84a]" },
  done: { icon: Check, label: "Done", tone: "text-[#4ade80]" },
  failed: { icon: AlertTriangle, label: "Failed", tone: "text-[#ff7a85]" },
  stopped: { icon: OctagonX, label: "Stopped", tone: "text-[#f5b84a]" },
};

/** The agents that are in use, appearing one by one as they start. Each opens its details. */
export function ResearchTeam({ members, unused, onSelect, selected, fleet = [], revisions = [] }: {
  members: TeamMember[]; unused: { agent: AgentKey; name: string; reason: string }[]; onSelect: (a: AgentKey) => void; selected: AgentKey | null;
  fleet?: FleetGroup[]; revisions?: PlanRevision[];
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
      {revisions.length ? (
        <ul aria-label="Plan revisions" className="m-0 flex list-none flex-col gap-1.5 p-0">
          {revisions.map((r, i) => (
            <li key={i} className="flex items-start gap-2 rounded-md border border-[#f5b84a]/50 bg-[#f5b84a]/10 px-2.5 py-1.5 text-xs text-[#f5b84a]">
              <RefreshCw aria-hidden size={13} className="mt-0.5 shrink-0" />
              <span>Re-planned: {r.reason} → {r.action}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {fleet.map((g) => (
        <div key={g.agent} data-fleet={g.agent}>
          <h3 className="m-0 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{g.title}</h3>
          <p className="m-0 mb-1 text-xs text-muted-foreground">{g.header}</p>
          <ul aria-label={g.title} className="m-0 flex list-none flex-col gap-1 p-0">
            {g.rows.map((r) => {
              const m = FLEET_MARK[r.status];
              return (
                <li key={r.key} data-status={r.status} title={r.summary ?? undefined}
                  className="flex items-baseline gap-2 rounded-md border border-border bg-card/50 px-2 py-1 text-xs">
                  <span aria-hidden className={cn("h-2 w-2 shrink-0 translate-y-px rounded-full", m.dot)} />
                  <span className="shrink-0 font-semibold">{r.label}</span>
                  <span className="min-w-0 flex-1 truncate text-muted-foreground">{r.status === "working" ? r.action : r.summary || r.action}</span>
                  <span className={cn("shrink-0 font-medium", m.tone)}>{r.outcome ?? m.label}</span>
                </li>
              );
            })}
          </ul>
          {g.collapsed ? <p className="m-0 mt-1 text-xs text-muted-foreground">{g.collapsed} finished</p> : null}
        </div>
      ))}
      {unused.length ? (
        <div className="text-xs text-muted-foreground">
          <p className="m-0 mb-1 font-medium">Did not run</p>
          <ul className="m-0 list-none space-y-0.5 p-0">{unused.map((u) => <li key={u.agent}>{u.name}: {u.reason}</li>)}</ul>
        </div>
      ) : null}
    </section>
  );
}
