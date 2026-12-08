import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import {
  foldEvents, initialState, mergeSnapshot, reduceEvent, type InvestigationEvent, type InvestigationViewState,
} from "@/state/investigation";

export interface UseInvestigation {
  state: InvestigationViewState;
  loading: boolean;
  error: string | null;
  /** "stream" while connected, "reconnecting" after a drop, "idle" once the investigation has ended. */
  transport: "stream" | "reconnecting" | "idle";
  refresh: () => Promise<void>;
}

const parse = (data: string): InvestigationEvent | null => {
  try {
    const v: unknown = JSON.parse(data);
    return v && typeof v === "object" && typeof (v as { type?: unknown }).type === "string" ? (v as InvestigationEvent) : null;
  } catch {
    return null;
  }
};

/**
 * The investigation's live state: the stored event history replayed from the start, then the live stream. After a dropped
 * connection the stream resumes after the last sequence number seen, so nothing is shown twice or invented. The stored
 * status is fetched again when the stream ends, because it is authoritative.
 */
export function useInvestigation(id: string | undefined): UseInvestigation {
  const [state, setState] = useState<InvestigationViewState>(initialState);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [transport, setTransport] = useState<UseInvestigation["transport"]>("idle");
  const last = useRef(0);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    let es: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | null = null;
    last.current = 0;
    setState(initialState());
    setLoading(true);
    setError(null);

    const snapshot = async () => {
      try {
        const snap = await api.investigation(id);
        if (!cancelled) setState((s) => mergeSnapshot(s, snap));
        return snap.status;
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
        return null;
      }
    };
    const open = () => {
      if (cancelled || typeof EventSource === "undefined") return;
      setTransport("stream");
      es = new EventSource(api.eventsUrl(id, last.current));
      es.onmessage = (m: MessageEvent<string>) => {
        const ev = parse(m.data);
        if (!ev) return;
        if (typeof ev.seq === "number") last.current = Math.max(last.current, ev.seq);
        setState((s) => reduceEvent(s, ev));
      };
      es.addEventListener("end", async () => {
        es?.close();
        es = null;
        await snapshot();
        if (!cancelled) setTransport("idle");
      });
      es.onerror = () => {
        es?.close();
        es = null;
        if (cancelled) return;
        setTransport("reconnecting");
        retry = setTimeout(open, 1500);
      };
    };

    (async () => {
      await snapshot();
      if (cancelled) return;
      setLoading(false);
      open();
    })();
    return () => {
      cancelled = true;
      es?.close();
      if (retry) clearTimeout(retry);
    };
  }, [id, tick]);

  return useMemo(() => ({ state, loading, error, transport, refresh: async () => setTick((t) => t + 1) }), [state, loading, error, transport]);
}

/** Replays a stored event list at once (tests, and the demo replay of a finished run). */
export const replay = (events: InvestigationEvent[]) => foldEvents(events);
