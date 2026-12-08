import { useCallback, useEffect, useRef, useState } from "react";
import { frequencyBands, rmsLevel, smooth, smoothBands, waveformPeaks } from "@/components/landing/audio";

export type RecorderStatus = "idle" | "requesting" | "recording" | "stopped" | "denied" | "no-microphone" | "unsupported" | "error";

export const RECORDER_MESSAGES: Partial<Record<RecorderStatus, string>> = {
  denied: "Microphone access was blocked. Allow it in the browser's site settings, or type the instruction.",
  "no-microphone": "No microphone was found. You can type the instruction instead.",
  unsupported: "This browser cannot record audio here. You can type the instruction instead.",
};

const BANDS = 8;
const LIVE_BARS = 48;
const SAMPLE_MS = 60;
const SAVED_BARS = 64;

export const recorderSupported = () =>
  typeof MediaRecorder !== "undefined" && typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;

export function statusForError(err: unknown): RecorderStatus {
  const name = (err as { name?: string } | null)?.name ?? "";
  if (name === "NotAllowedError" || name === "SecurityError" || name === "PermissionDeniedError") return "denied";
  if (name === "NotFoundError" || name === "DevicesNotFoundError" || name === "OverconstrainedError") return "no-microphone";
  return "error";
}

/**
 * Records the microphone with MediaRecorder and analyses it with an AnalyserNode: smoothed amplitude and 8 frequency
 * bands for the sphere, a live bar history while recording and the peaks of the whole take afterwards.
 */
export function useVoiceRecorder(onRecorded: (blob: Blob) => void) {
  const [status, setStatus] = useState<RecorderStatus>("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [level, setLevel] = useState(0);
  const [bands, setBands] = useState<number[]>(() => new Array(BANDS).fill(0));
  const [live, setLive] = useState<number[]>([]);
  const [peaks, setPeaks] = useState<number[]>([]);
  const cb = useRef(onRecorded);
  cb.current = onRecorded;
  const parts = useRef<{ stream?: MediaStream; ctx?: AudioContext; raf?: number; rec?: MediaRecorder }>({});

  const teardown = useCallback(() => {
    const p = parts.current;
    if (p.raf !== undefined) cancelAnimationFrame(p.raf);
    p.stream?.getTracks().forEach((t) => t.stop());
    void p.ctx?.close().catch(() => undefined);
    parts.current = {};
    setLevel(0);
    setBands(new Array(BANDS).fill(0));
  }, []);

  useEffect(() => () => {
    const rec = parts.current.rec;
    if (rec && rec.state !== "inactive") { rec.onstop = null; rec.stop(); }
    teardown();
  }, [teardown]);

  const fail = (s: RecorderStatus, detail?: string) => {
    setStatus(s);
    setMessage(RECORDER_MESSAGES[s] ?? `The microphone could not be used${detail ? `: ${detail}` : ""}.`);
  };

  const start = useCallback(async (): Promise<boolean> => {
    if (!recorderSupported()) { fail("unsupported"); return false; }
    setStatus("requesting");
    setMessage(null);
    setPeaks([]);
    setLive([]);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      fail(statusForError(err), err instanceof Error ? err.message : undefined);
      return false;
    }
    try {
      const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AC();
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      ctx.createMediaStreamSource(stream).connect(analyser);
      const rec = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      const history: number[] = [];
      rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
      rec.onstop = () => {
        const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
        teardown();
        setPeaks(waveformPeaks(history, SAVED_BARS));
        setStatus("stopped");
        cb.current(blob);
      };
      parts.current = { stream, ctx, rec };
      const td = new Uint8Array(analyser.fftSize);
      const fd = new Uint8Array(analyser.frequencyBinCount);
      let lvl = 0;
      let bnd: number[] = new Array(BANDS).fill(0);
      let lastSample = 0;
      const tick = (now: number) => {
        analyser.getByteTimeDomainData(td);
        analyser.getByteFrequencyData(fd);
        lvl = smooth(lvl, rmsLevel(td));
        bnd = smoothBands(bnd, frequencyBands(fd, BANDS, ctx.sampleRate));
        if (now - lastSample >= SAMPLE_MS) {
          lastSample = now;
          history.push(lvl);
          setLevel(lvl);
          setBands(bnd);
          setLive(history.slice(-LIVE_BARS));
        }
        parts.current.raf = requestAnimationFrame(tick);
      };
      parts.current.raf = requestAnimationFrame(tick);
      rec.start(250);
      setStatus("recording");
      return true;
    } catch (err) {
      stream.getTracks().forEach((t) => t.stop());
      teardown();
      fail("error", err instanceof Error ? err.message : undefined);
      return false;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [teardown]);

  const stop = useCallback(() => {
    const rec = parts.current.rec;
    if (rec && rec.state !== "inactive") rec.stop();
  }, []);

  const reset = useCallback(() => { setStatus("idle"); setMessage(null); setPeaks([]); setLive([]); }, []);

  return { status, message, level, bands, live, peaks, supported: recorderSupported(), start, stop, reset };
}
