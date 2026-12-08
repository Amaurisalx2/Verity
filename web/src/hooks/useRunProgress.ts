import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { fromStatus, initialProgress, isActive, parseEvent, reduceEvent, type RunProgress } from "./runProgress";

export interface RunProgressResult {
  progress: RunProgress;
  loading: boolean;
  error: string | null;
  /** "stream" while the event stream is open, "polling" after it failed, "idle" otherwise. */
  transport: "stream" | "polling" | "idle";
}

/**
 * Run progress: a first fetch of the status, then the SSE stream merged over it. When the stream fails the
 * hook polls the status every 2 seconds until the run ends.
 */
export function useRunProgress(runId: string, onFinished?: () => void): RunProgressResult {
  const [progress, setProgress] = useState<RunProgress>(initialProgress);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [transport, setTransport] = useState<RunProgressResult["transport"]>("idle");
  const finished = useRef(onFinished);
  finished.current = onFinished;

  useEffect(() => {
    let cancelled = false;
    let es: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    setProgress(initialProgress());
    setLoading(true);
    setError(null);

    const refresh = async (): Promise<RunProgress | null> => {
      try {
        const p = fromStatus(await api.runStatus(runId));
        if (cancelled) return null;
        setProgress(p);
        setError(null);
        return p;
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
        return null;
      }
    };
    const done = () => {
      setTransport("idle");
      finished.current?.();
    };
    const poll = () => {
      setTransport("polling");
      const tick = async () => {
        const p = await refresh();
        if (cancelled) return;
        if (p && !isActive(p.status)) return done();
        timer = setTimeout(tick, 2000);
      };
      timer = setTimeout(tick, 2000);
    };
    const stream = () => {
      if (typeof EventSource === "undefined") return poll();
      setTransport("stream");
      es = new EventSource(api.eventsUrl(runId));
      es.onmessage = (m: MessageEvent<string>) => {
        const ev = parseEvent(m.data);
        if (ev) setProgress((s) => reduceEvent(s, ev));
      };
      es.addEventListener("end", async () => {
        es?.close();
        es = null;
        await refresh(); // the stored status is authoritative once the stream is over
        if (!cancelled) done();
      });
      es.onerror = () => {
        es?.close();
        es = null;
        if (!cancelled) poll();
      };
    };

    (async () => {
      const p = await refresh();
      if (cancelled) return;
      setLoading(false);
      if (p && isActive(p.status)) stream();
      else if (!p) poll();
    })();

    return () => {
      cancelled = true;
      es?.close();
      if (timer) clearTimeout(timer);
    };
  }, [runId]);

  return { progress, loading, error, transport };
}
