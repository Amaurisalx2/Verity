import { AGENTS, type AgentKey, type InvestigationViewState, type TaskState } from "@/state/investigation";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import { StatusIcon, StatusPill } from "./icons";
import { AGENT_STATUS_VIEW, STOPPED_VIEW, formatSeconds, outputRows, runStopped, taskDependencies, taskViewIn } from "./present";
import { agentStatus } from "@/state/investigation";

const REASON_LABEL: Record<string, string> = { blocked: "Why blocked", not_applicable: "Why not applicable", needs_review: "Why review is needed", partial: "Limitation", failed: "Why it failed" };

function TaskBlock({ task, state }: { task: TaskState; state: InvestigationViewState }) {
  const view = taskViewIn(state, task);
  const deps = taskDependencies(state, task);
  const rows = outputRows(task.outputs);
  const secs = formatSeconds(task.seconds);
  const parsed = state.papers[task.paper_id]?.parsed;
  const limitations = task.key === "ingest" && parsed ? parsed.limitations : [];
  return (
    <li className="rounded-lg border border-border bg-card/60 p-3" data-task={task.task_id}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="m-0 text-sm font-semibold">{task.title}</p>
          <p className="m-0 text-xs text-muted-foreground">{task.paper_id ? `Paper ${task.paper_id}` : "All papers"}{secs ? ` · ${secs}` : ""}</p>
        </div>
        <StatusPill view={view} />
      </div>
      {task.reason ? (
        <p className="mb-0 mt-2 text-xs"><span className="text-muted-foreground">{REASON_LABEL[task.status] ?? "Reason"}: </span>{task.reason}</p>
      ) : null}
      {task.errors.length ? (
        <ul className="mb-0 mt-2 list-disc pl-5 text-xs text-[#ff7a85]">
          {task.errors.map((e, i) => <li key={i}>{e}</li>)}
        </ul>
      ) : null}
      {limitations.length ? (
        <div className="mt-2 text-xs">
          <p className="m-0 text-muted-foreground">Parsing limitations</p>
          <ul className="m-0 list-disc pl-5">{limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        </div>
      ) : null}
      {rows.length ? (
        <dl className="mb-0 mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          {rows.map((r) => (
            <div key={r.label} className="contents">
              <dt className="text-muted-foreground">{r.label}</dt>
              <dd className="m-0 break-words font-medium">{r.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {deps.length ? (
        <div className="mt-2 text-xs">
          <p className="m-0 text-muted-foreground">Waits for (derived from the task type, not reported by the server)</p>
          <ul className="m-0 mt-0.5 flex list-none flex-wrap gap-1 p-0">
            {deps.map((d) => (
              <li key={d.key} className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5">
                {d.status ? <StatusIcon icon={d.status.icon} /> : null}
                <span>{d.title}</span>
                <span className="text-muted-foreground">
                  {d.agent ? `· ${AGENTS[d.agent].name}` : ""} {d.status ? `· ${d.status.label}` : "· not in the plan"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </li>
  );
}

/** Right drawer: what one agent is responsible for and every task it has (per paper) with outputs and reasons. */
export function AgentSheet({ agent, state, onClose }: { agent: AgentKey | null; state: InvestigationViewState; onClose: () => void }) {
  const meta = agent ? AGENTS[agent] : null;
  const tasks = agent ? Object.values(state.tasks).filter((t) => t.agent === agent) : [];
  const status = agent ? agentStatus(state, agent) : "idle";
  const stopped = status === "working" && runStopped(state);
  const view = stopped ? STOPPED_VIEW : AGENT_STATUS_VIEW[status];
  const note =
    stopped ? "It was working when the investigation stopped; nothing is running now."
    : status === "working" ? "Processing now."
    : status === "waiting" ? "Some of its work is finished; it is waiting for the rest to be released."
    : status === "queued" ? "Planned, not started yet."
    : status === "idle" ? "No task has been assigned to this agent in this investigation."
    : "Finished; nothing is running.";
  return (
    <Sheet open={agent !== null} onOpenChange={(o) => { if (!o) onClose(); }}>
      <SheetContent>
        {meta ? (
          <>
            <SheetTitle className="m-0 pr-8 text-lg font-semibold" style={{ color: meta.accent }}>{meta.name}</SheetTitle>
            <SheetDescription className="m-0 text-sm text-muted-foreground">{meta.responsibility}</SheetDescription>
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill view={view} />
              <span className="text-xs text-muted-foreground">{note}</span>
            </div>
            <h3 className="m-0 mt-2 text-sm font-semibold">Tasks ({tasks.length})</h3>
            {tasks.length ? (
              <ul className="m-0 flex list-none flex-col gap-2 p-0">
                {tasks.map((t) => <TaskBlock key={t.task_id} task={t} state={state} />)}
              </ul>
            ) : (
              <p className="m-0 text-sm text-muted-foreground">Nothing to show yet.</p>
            )}
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
