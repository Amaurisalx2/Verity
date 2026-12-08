import { useCallback, useEffect, useRef, useState } from "react";

interface RecResult { isFinal: boolean; 0: { transcript: string } }
interface Rec extends EventTarget {
  lang: string; continuous: boolean; interimResults: boolean;
  start(): void; stop(): void; abort(): void;
  onresult: ((e: { results: ArrayLike<RecResult> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
}
type RecCtor = new () => Rec;

const ctor = (): RecCtor | null => {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

/** Split recognition results into the settled text and the still-changing tail. */
export function collectTranscript(results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>): { final: string; interim: string } {
  let final = "";
  let interim = "";
  for (let i = 0; i < results.length; i++) {
    const t = results[i][0].transcript;
    if (results[i].isFinal) final += t;
    else interim += t;
  }
  return { final: final.trim(), interim: interim.trim() };
}

const join = (a: string, b: string) => [a, b].filter(Boolean).join(" ");

/** Browser speech recognition with live interim text. `stop()` resolves with everything heard once recognition has ended. */
export function useSpeechRecognition() {
  const supported = ctor() !== null;
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const rec = useRef<Rec | null>(null);
  const heard = useRef("");
  const waiters = useRef<((t: string) => void)[]>([]);

  const finish = useCallback(() => {
    setListening(false);
    setInterim("");
    rec.current = null;
    waiters.current.splice(0).forEach((w) => w(heard.current));
  }, []);

  const start = useCallback(() => {
    const C = ctor();
    if (!C) return false;
    const r = new C();
    r.lang = navigator.language || "en-US";
    r.continuous = true;
    r.interimResults = true;
    heard.current = "";
    setText("");
    setInterim("");
    setError(null);
    r.onresult = (e) => {
      const { final, interim: tail } = collectTranscript(e.results);
      heard.current = join(final, tail);
      setText(final);
      setInterim(tail);
    };
    r.onerror = (e) => {
      if (e.error !== "no-speech" && e.error !== "aborted") setError(e.error === "not-allowed" ? "Speech recognition was not allowed." : `Speech recognition error: ${e.error}.`);
    };
    r.onend = finish;
    try {
      r.start();
    } catch {
      return false;
    }
    rec.current = r;
    setListening(true);
    return true;
  }, [finish]);

  const stop = useCallback((): Promise<string> => {
    const r = rec.current;
    if (!r) return Promise.resolve(heard.current);
    return new Promise<string>((resolve) => {
      const t = setTimeout(() => { finish(); }, 2000);
      waiters.current.push((v) => { clearTimeout(t); resolve(v); });
      try { r.stop(); } catch { finish(); }
    });
  }, [finish]);

  useEffect(() => () => { try { rec.current?.abort(); } catch { /* already stopped */ } }, []);

  return { supported, listening, interim, text, error, start, stop };
}
