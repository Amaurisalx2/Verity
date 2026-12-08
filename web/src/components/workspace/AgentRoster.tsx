import type { AgentKey, InvestigationViewState } from "@/state/investigation";
import { cn } from "@/lib/utils";
import { StatusPill } from "./icons";
import { agentCards } from "./present";

/** The eight agents. Status, current task and latest output are read from the (possibly paper-scoped) reducer state. */
export function AgentRoster({ state, onSelect, selected }: { state: InvestigationViewState; onSelect: (a: AgentKey) => void; selected: AgentKey | null }) {
  const cards = agentCards(state);
  return (
    <ul aria-label="Agents" className="m-0 flex list-none flex-col gap-2 p-0">
      {cards.map((c) => (
        <li key={c.agent}>
          <button type="button" onClick={() => onSelect(c.agent)} aria-haspopup="dialog" aria-label={`${c.name}: ${c.view.label}. Open details`}
            data-agent={c.agent} data-status={c.status}
            className={cn("relative block w-full cursor-pointer overflow-hidden rounded-lg border bg-card/70 p-3 text-left transition-colors hover:bg-card",
              selected === c.agent ? "border-primary" : "border-border", c.status === "idle" && "opacity-80")}>
            <span aria-hidden className="absolute inset-y-0 left-0 w-1" style={{ background: c.accent }} />
            <span className="flex items-start justify-between gap-2 pl-1.5">
              <span className="text-sm font-semibold" style={{ color: c.accent }}>{c.name}</span>
              <StatusPill view={c.view} />
            </span>
            <span className="mt-1 block pl-1.5 text-xs text-muted-foreground">{c.responsibility}</span>
            <span className="mt-1.5 block pl-1.5 text-xs">
              <span className="text-muted-foreground">Task: </span>
              {c.headline ?? <span className="text-muted-foreground">none assigned yet</span>}
            </span>
            {c.output ? (
              <span className="mt-0.5 block pl-1.5 text-xs">
                <span className="text-muted-foreground">Latest output: </span>
                <span className="font-medium">{c.output}</span>
              </span>
            ) : null}
            {c.reason ? (
              <span className="mt-0.5 block pl-1.5 text-xs">
                <span className="text-muted-foreground">Reason: </span>{c.reason}
              </span>
            ) : null}
            {c.status === "working" && !c.stopped ? (
              <span aria-hidden className="absolute inset-x-0 bottom-0 h-0.5 motion-safe:animate-pulse" style={{ background: c.accent }} />
            ) : null}
          </button>
        </li>
      ))}
    </ul>
  );
}
