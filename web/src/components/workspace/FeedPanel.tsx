import { AGENTS, type FeedItem } from "@/state/investigation";
import { cn } from "@/lib/utils";
import { StatusIcon, TONE_BORDER, TONE_TEXT } from "./icons";
import { FEED_KIND_VIEW, clockTime, feedNewestFirst } from "./present";

/** The activity feed: persisted events as sentences, newest first. Kinds differ in icon, label and colour; errors stand out. */
export function FeedPanel({ feed, empty }: { feed: FeedItem[]; empty: string }) {
  if (feed.length === 0) return <p className="m-0 text-sm text-muted-foreground">{empty}</p>;
  return (
    <ol aria-label="Activity, newest first" className="m-0 flex list-none flex-col gap-1.5 p-0">
      {feedNewestFirst(feed).map((item) => {
        const view = FEED_KIND_VIEW[item.kind];
        const agent = item.agent ? AGENTS[item.agent] : null;
        return (
          <li key={item.seq} data-kind={item.kind}
            className={cn("rounded-md border-l-2 bg-card/50 py-1.5 pl-2.5 pr-2 text-sm", TONE_BORDER[view.tone],
              item.kind === "error" && "bg-[#ff7a85]/10", item.kind === "milestone" && "font-medium")}
            style={agent && item.kind === "agent" ? { borderLeftColor: agent.accent } : undefined}>
            <div className="flex items-center gap-2 text-xs">
              <span className={cn("inline-flex items-center gap-1 font-semibold", TONE_TEXT[view.tone])}>
                <StatusIcon icon={view.icon} />
                {view.label}
              </span>
              {agent ? <span style={{ color: agent.accent }}>{agent.name}</span> : null}
              {item.paper_id ? <span className="text-muted-foreground">{item.paper_id}</span> : null}
              <time className="ml-auto text-muted-foreground">{clockTime(item.ts)}</time>
            </div>
            <p className="m-0 mt-0.5">{item.text}</p>
          </li>
        );
      })}
    </ol>
  );
}
