import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FileText, Loader2, Mic, Paperclip, Play, Square, TriangleAlert } from "lucide-react";
import { api, ApiError, auth } from "@/api/client";
import type { Health, InvestigationFile } from "@/api/types";
import { ParticleSphere } from "@/components/sphere";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Input, Textarea } from "@/components/ui/input";
import { LiveActivity } from "@/components/live/LiveActivity";
import { PhaseStrip } from "@/components/live/PhaseStrip";
import { setupProgress, stripItems, type LiveStep } from "@/components/live/liveModel";
import { DropZone } from "@/components/landing/DropZone";
import { FileTable } from "@/components/landing/FileTable";
import { Waveform } from "@/components/landing/Waveform";
import { includesCode, knownPapers, noModelKeys, startBlockReason, startBody } from "@/components/landing/files";
import { transcribeRecording, type TranscriptOutcome } from "@/components/landing/voiceFlow";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";

const ARCHIVE = /\.(zip|tar|tgz|gz|7z)$/i;
const errText = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof TypeError ? "Cannot reach the Verity server." : e instanceof Error ? e.message : String(e));

export function LandingPage() {
  const nav = useNavigate();
  const [files, setFiles] = useState<InvestigationFile[]>([]);
  const [invId, setInvId] = useState<string | null>(null);
  const invPromise = useRef<Promise<string> | null>(null);
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const [uploading, setUploading] = useState(0);
  const [assigning, setAssigning] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [instruction, setInstruction] = useState("");
  const [voiceUsed, setVoiceUsed] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [log, setLog] = useState<LiveStep[]>([]);
  const [suppPaper, setSuppPaper] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [needsToken, setNeedsToken] = useState(false);
  const [token, setToken] = useState("");
  const retry = useRef<(() => Promise<void>) | null>(null);
  const speechStop = useRef<Promise<string> | null>(null);
  const speechOn = useRef(false);

  const speech = useSpeechRecognition();
  const papers = knownPapers(files);
  const hasCode = includesCode(files);
  const noKeys = health ? noModelKeys(health.keys_present) : false;
  const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;
  /** Adds a step to the live path, or updates it in place (the path keeps its order). */
  const mark = useCallback((id: string, text: string, state: LiveStep["state"], detail?: string) =>
    setLog((prev) => (prev.some((x) => x.id === id) ? prev.map((x) => (x.id === id ? { ...x, text, state, detail } : x)) : [...prev, { id, text, state, detail }])), []);
  const uploadSeq = useRef(0);

  /** Runs `action`; a 401 opens the token field and remembers the action to retry once a token is saved. */
  const guarded = useCallback(async (action: () => Promise<void>) => {
    try {
      await action();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        retry.current = () => guarded(action);
        setNeedsToken(true);
        setError("This server asks for an access token. Enter it to continue.");
      } else setError(errText(e));
    }
  }, []);

  const loadHealth = useCallback(() => guarded(async () => {
    const h = await api.health();
    setHealth(h);
  }), [guarded]);
  useEffect(() => { void loadHealth(); }, [loadHealth]);

  const ensureInvestigation = () => {
    if (!invPromise.current) {
      invPromise.current = api.createInvestigation().then((r) => { setInvId(r.investigation_id); return r.investigation_id; })
        .catch((e) => { invPromise.current = null; throw e; });
    }
    return invPromise.current;
  };

  const upload = (list: File[], role: "auto" | "supplement", paperId?: string) => {
    if (!list.length) return;
    if (role === "supplement" && !paperId && list.some((f) => ARCHIVE.test(f.name))) {
      setError("Choose which paper an archive belongs to before adding it; archives without a paper are read as papers.");
      return;
    }
    setError(null);
    setUploading((n) => n + 1);
    setStatus(`Uploading ${list.length} file${list.length === 1 ? "" : "s"}…`);
    const stepId = `upload-${++uploadSeq.current}`;
    const noun = `${list.length} file${list.length === 1 ? "" : "s"}`;
    mark(stepId, `Uploading ${noun}`, "active");
    chain.current = chain.current.then(() => guarded(async () => {
      const id = await ensureInvestigation();
      const recs = await api.addFiles(id, list, { role, paper_id: paperId });
      setFiles((prev) => [...prev, ...recs]);
      const bad = recs.filter((r) => r.status !== "accepted").length;
      setStatus(`${recs.length} file${recs.length === 1 ? "" : "s"} uploaded: ${recs.length - bad} accepted${bad ? `, ${bad} need attention` : ""}.`);
      mark(stepId, `${noun} received`, bad ? "error" : "done", bad ? `${bad} need attention` : `${recs.length} accepted`);
    })).finally(() => setUploading((n) => n - 1));
  };

  const assign = (fileId: string, paperId: string) => {
    if (!invId) return;
    setAssigning(fileId);
    void guarded(async () => {
      const rec = await api.assignFile(invId, fileId, paperId);
      setFiles((prev) => prev.map((f) => (f.file_id === fileId ? rec : f)));
      setStatus(`${rec.name} assigned to ${paperId}.`);
    }).finally(() => setAssigning(null));
  };

  // ---- voice ----
  const applyTranscript = (o: TranscriptOutcome) => {
    if (o.text) {
      setInstruction(o.text);
      setVoiceUsed(true);
      setVoiceNote(o.via === "browser" ? "Transcribed by your browser's speech recognition. Please check it before starting." : "Please check it before starting.");
      mark("transcribe", "Transcription complete", "done");
    } else {
      setVoiceNote(o.message);
      mark("transcribe", "Transcription failed", "error", o.message ?? undefined);
    }
  };

  const runTranscribe = useCallback(async (blob: Blob, browserText: string) => {
    setTranscribing(true);
    mark("transcribe", "Transcribing", "active");
    try {
      await guarded(async () => {
        applyTranscript(await transcribeRecording({ blob, investigationId: invId ?? undefined, serverStt: health?.stt_configured, transcribe: api.transcribe, browserText }));
      });
    } finally { setTranscribing(false); }
  }, [guarded, invId, health]);

  const recorder = useVoiceRecorder((blob) => {
    void (async () => {
      const browserText = speechStop.current ? await speechStop.current : "";
      speechStop.current = null;
      await runTranscribe(blob, browserText);
    })();
  });
  const recording = recorder.status === "recording" || (speech.listening && !recorder.supported);

  const toggleMic = async () => {
    if (recorder.status === "recording") {
      mark("listen", "Instructions recorded", "done");
      speechStop.current = speechOn.current ? speech.stop() : null;
      speechOn.current = false;
      recorder.stop();
      return;
    }
    if (speech.listening) {
      speechOn.current = false;
      const text = await speech.stop();
      mark("listen", "Instructions recorded", "done");
      applyTranscript(text.trim() ? { text: text.trim(), via: "browser", message: null } : { text: "", via: "none", message: "No speech was recognised." });
      return;
    }
    setVoiceNote(null);
    mark("listen", "Listening to instructions", "active");
    const useBrowser = speech.supported && health?.stt_configured !== true;
    if (recorder.supported) {
      if (!(await recorder.start())) return;
      if (useBrowser) speechOn.current = speech.start();
    } else if (speech.supported) {
      speechOn.current = speech.start();
      if (!speechOn.current) setVoiceNote("Voice is unavailable here. You can type the instruction instead.");
    } else setVoiceNote("Voice is unavailable here. You can type the instruction instead.");
  };

  // ---- start ----
  const block = startBlockReason(files, { uploading: uploading > 0, busy: starting, recording, transcribing });

  const start = () => {
    if (!invId || block) return;
    setStarting(true);
    setError(null);
    mark("start", "Starting the investigation", "active");
    void guarded(async () => {
      const h = health ?? (await api.health());
      setHealth(h);
      await api.startInvestigation(invId, startBody({ instruction, voiceUsed, noLlm: noKeys, noCode: false, hasCode }) /* no model key: only the deterministic steps run, and the plan says why */);
      mark("start", "Investigation started", "done");
      if (canSpeak) {
        try { window.speechSynthesis.speak(new SpeechSynthesisUtterance("Starting the investigation.")); } catch { /* optional */ }
      }
      nav(`/i/${invId}`);
    }).finally(() => setStarting(false));
  };

  const saveToken = () => {
    auth.set(token.trim() || null);
    setNeedsToken(false);
    setError(null);
    const r = retry.current;
    retry.current = null;
    void (r ? r() : loadHealth());
  };

  const sphereState = recording ? "listening" : uploading > 0 || starting || transcribing ? "thinking" : "idle";
  const recStatusText = recorder.status === "requesting" ? "Waiting for microphone permission…" : recording ? "Recording. Press the microphone again to stop." : transcribing ? "Transcribing…" : "";
  const caption = speech.listening ? [speech.text, speech.interim].filter(Boolean).join(" ") : "";
  const micMessage = recorder.message ?? voiceNote;
  const accepted = papers.length;
  const needsAttention = files.some((f) => f.status !== "accepted");
  const typed = instruction.trim().length > 0;
  useEffect(() => { if (typed && !voiceUsed) mark("typed", "Instruction written", "done"); }, [typed, voiceUsed, mark]);
  const interacted = log.length > 0 || typed;
  const progress = setupProgress({ papers: accepted, instructionStarted: typed, starting });
  const strip = useMemo(() => stripItems(null, { papers: accepted, instruction: typed }), [accepted, typed]);
  const steps = useMemo(() => log, [log]);

  return (
    <div className={cn("verity flex min-h-screen flex-col items-center px-4 pb-16 transition-[padding] duration-300", interacted && "lg:pr-[21rem]")}>
      <header className="flex w-full max-w-[64rem] justify-end pt-4 text-sm">
        <Link to="/runs" className="rounded px-1 text-muted-foreground underline-offset-4 hover:underline">Earlier investigations</Link>
      </header>

      {interacted && (
        <div className="z-20 mt-4 w-full max-w-[48rem] lg:fixed lg:right-4 lg:top-16 lg:bottom-4 lg:mt-0 lg:w-80 lg:max-w-none">
          <LiveActivity steps={steps} progress={progress} className="h-72 lg:h-full" />
        </div>
      )}

      <main className="flex w-full max-w-[48rem] flex-col items-center gap-5">
        <div className="w-[min(90vw,52vh,600px)]">
          <ParticleSphere state={sphereState} audioLevel={recorder.status === "recording" ? recorder.level : 0} audioBands={recorder.status === "recording" ? recorder.bands : undefined} />
        </div>

        <div className="text-center">
          <h1 className="m-0 text-4xl font-semibold tracking-tight">Verity</h1>
          <p className="m-0 mt-1 text-lg text-muted-foreground">Every claim deserves proof.</p>
          <p className="mx-auto mt-3 max-w-xl text-sm text-muted-foreground">
            Give it a paper and its data or code. Verity checks each claim against the evidence and reports what holds up, what does not, and what could not be checked.
          </p>
        </div>

        <PhaseStrip items={strip} className="w-[min(92vw,54rem)]" />

        <section aria-label="Papers and instruction" className="grid w-full gap-3 sm:grid-cols-[10.5rem_minmax(0,1fr)]">
          <div className="flex flex-row gap-2 sm:flex-col">
            <DropZone compact className="flex-1"
              label="Add papers" hint="PDFs, or a zip of papers. Several can be reviewed together."
              accept=".pdf,.zip,.tar,.tgz,.gz,.7z" icon={<FileText className="h-5 w-5" />}
              onFiles={(l) => upload(l, "auto")}
            />
            <DropZone compact className="flex-1"
              label="Add supplementary" hint="Data, code, zip archives, README, environment files."
              icon={<Paperclip className="h-5 w-5" />} disabled={papers.length === 0} disabledReason="Add a paper first."
              onFiles={(l) => upload(l, "supplement", papers.length === 1 ? papers[0] : suppPaper || undefined)}
            />
            {papers.length > 1 && (
              <label className="hidden items-center gap-1 text-xs text-muted-foreground sm:flex sm:flex-col sm:items-stretch">
                Belongs to
                <select value={suppPaper} onChange={(e) => setSuppPaper(e.target.value)} className="min-w-0 rounded-md border border-border bg-background px-2 py-1 text-sm text-foreground">
                  <option value="">Decide per file</option>
                  {papers.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </label>
            )}
          </div>

          <div className="flex min-w-0 flex-col gap-2">
            <label htmlFor="instruction" className="text-sm text-muted-foreground">
              {voiceUsed ? "This is what I understood" : "What should Verity look at? (optional)"}
            </label>
            <div className="relative">
              <Textarea
                id="instruction" rows={5} className="pr-14 font-[inherit]" value={instruction}
                placeholder={"For example: Check whether the headline result follows from the supplied data, and try to reproduce the main analysis. Leave empty for a full review.\n\nVerity will say a short acknowledgement when it starts."}
                onChange={(e) => setInstruction(e.target.value)}
              />
              <Button
                type="button" variant={recording ? "danger" : "outline"} size="icon" onClick={() => void toggleMic()}
                aria-pressed={recording} aria-label={recording ? "Stop recording" : "Record the instruction by voice"} title={recording ? "Stop recording" : "Speak the instruction"}
                className="absolute right-2 top-2 h-10 w-10 rounded-full"
              >
                {recording ? <Square aria-hidden="true" className="h-4 w-4" /> : <Mic aria-hidden="true" className="h-5 w-5" />}
              </Button>
            </div>
            {(recording || recorder.peaks.length > 0) && (
              <Waveform levels={recording ? recorder.live : recorder.peaks} bars={recording ? 48 : 64} />
            )}
            <div role="status" aria-live="polite" className="text-xs text-muted-foreground">
              {recStatusText}
              {caption && <span className="block text-foreground">{caption}</span>}
            </div>
            {micMessage && <p className="m-0 text-xs text-muted-foreground">{micMessage}</p>}
            {noKeys && (
              <p className="m-0 flex items-start gap-1.5 text-xs text-[var(--v-warn)]">
                <TriangleAlert aria-hidden="true" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                No model key is set on this server: only parsing and the deterministic checks will run. With keys, every run uses the AI steps.
              </p>
            )}
            <div className="flex items-center justify-between gap-3">
              <p id="start-reason" role="status" className="m-0 min-h-5 text-xs text-muted-foreground">{block ?? ""}</p>
              <Button size="lg" disabled={!!block || !invId} onClick={start} aria-describedby="start-reason" className="shrink-0 border-0">
                {starting ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" /> : <Play aria-hidden="true" className="h-4 w-4" />}
                Start investigation
              </Button>
            </div>
          </div>
        </section>

        <div role="status" aria-live="polite" className="min-h-5 w-full text-sm text-muted-foreground">
          {uploading > 0 && <Loader2 aria-hidden="true" className="mr-1 inline h-4 w-4 animate-spin" />}
          {status}
        </div>

        {files.length > 0 && (
          <details key={needsAttention ? "open" : "closed"} open={needsAttention} className="w-full text-sm">
            <summary className="cursor-pointer text-muted-foreground">Files added ({files.length})</summary>
            <div className="mt-2"><FileTable files={files} papers={papers} assigning={assigning} onAssign={assign} /></div>
          </details>
        )}

        {needsToken && (
          <form className="flex w-full items-end gap-2" onSubmit={(e) => { e.preventDefault(); saveToken(); }}>
            <label className="flex-1 text-sm text-muted-foreground">
              Access token
              <Input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} className="mt-1" />
            </label>
            <Button type="submit" variant="outline" className="border-border">Save token</Button>
          </form>
        )}

        <div role="alert" className="w-full">
          {error && <p className="m-0 rounded-lg border border-[var(--v-bad)] bg-card p-3 text-sm text-[var(--v-bad)]">{error}</p>}
        </div>
      </main>
    </div>
  );
}
