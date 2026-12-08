import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FileText, Loader2, Mic, Paperclip, Square, TriangleAlert } from "lucide-react";
import { api, ApiError, auth } from "@/api/client";
import type { Health, InvestigationFile } from "@/api/types";
import { ParticleSphere } from "@/components/sphere";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { DropZone } from "@/components/landing/DropZone";
import { FileTable } from "@/components/landing/FileTable";
import { Waveform } from "@/components/landing/Waveform";
import { includesCode, knownPapers, noModelKeys, startBlockReason, startBody } from "@/components/landing/files";
import { transcribeRecording, type TranscriptOutcome } from "@/components/landing/voiceFlow";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";

const ARCHIVE = /\.(zip|tar|tgz|gz|7z)$/i;
const errText = (e: unknown) => (e instanceof ApiError ? e.message : e instanceof TypeError ? "Cannot reach the Verity server." : e instanceof Error ? e.message : String(e));

function Check({ id, checked, onChange, children, hint }: { id: string; checked: boolean; onChange: (v: boolean) => void; children: string; hint?: string }) {
  return (
    <label htmlFor={id} className="flex cursor-pointer items-start gap-2 text-sm">
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-1 h-4 w-4 accent-[var(--v-accent)]" />
      <span>{children}{hint && <span className="block text-xs text-muted-foreground">{hint}</span>}</span>
    </label>
  );
}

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
  const [noLlm, setNoLlm] = useState(false);
  const [noCode, setNoCode] = useState(false);
  const [speakAck, setSpeakAck] = useState(false);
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
    if (noModelKeys(h.keys_present)) setNoLlm(true);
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
    chain.current = chain.current.then(() => guarded(async () => {
      const id = await ensureInvestigation();
      const recs = await api.addFiles(id, list, { role, paper_id: paperId });
      setFiles((prev) => [...prev, ...recs]);
      const bad = recs.filter((r) => r.status !== "accepted").length;
      setStatus(`${recs.length} file${recs.length === 1 ? "" : "s"} uploaded: ${recs.length - bad} accepted${bad ? `, ${bad} need attention` : ""}.`);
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
    } else setVoiceNote(o.message);
  };

  const runTranscribe = useCallback(async (blob: Blob, browserText: string) => {
    setTranscribing(true);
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
      speechStop.current = speechOn.current ? speech.stop() : null;
      speechOn.current = false;
      recorder.stop();
      return;
    }
    if (speech.listening) {
      speechOn.current = false;
      const text = await speech.stop();
      applyTranscript(text.trim() ? { text: text.trim(), via: "browser", message: null } : { text: "", via: "none", message: "No speech was recognised." });
      return;
    }
    setVoiceNote(null);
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
  const modelBlock = noKeys && !noLlm ? "No language-model key is configured on the server. Keep “Run without a language model” on." : null;
  const block = startBlockReason(files, { uploading: uploading > 0, busy: starting, recording, transcribing }) ?? modelBlock;

  const start = () => {
    if (!invId || block) return;
    setStarting(true);
    setError(null);
    void guarded(async () => {
      const h = health ?? (await api.health());
      setHealth(h);
      await api.startInvestigation(invId, startBody({ instruction, voiceUsed, noLlm, noCode, hasCode }));
      if (speakAck && canSpeak) {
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

  return (
    <div className="verity flex min-h-screen flex-col items-center px-4 pb-16">
      <header className="flex w-full max-w-[64rem] justify-end pt-4 text-sm">
        <Link to="/runs" className="rounded px-1 text-muted-foreground underline-offset-4 hover:underline">Earlier investigations</Link>
      </header>

      <main className="flex w-full max-w-[48rem] flex-col items-center gap-6">
        <div className="w-[min(70vw,32vh,340px)]">
          <ParticleSphere state={sphereState} audioLevel={recorder.status === "recording" ? recorder.level : 0} audioBands={recorder.status === "recording" ? recorder.bands : undefined} />
        </div>

        <div className="text-center">
          <h1 className="m-0 text-4xl font-semibold tracking-tight">Verity</h1>
          <p className="m-0 mt-1 text-lg text-muted-foreground">Every claim deserves proof.</p>
          <p className="mx-auto mt-3 max-w-xl text-sm text-muted-foreground">
            Give it a paper and its data or code. Verity checks each claim against the evidence and reports what holds up, what does not, and what could not be checked.
          </p>
        </div>

        <section aria-label="Add files" className="grid w-full gap-3 sm:grid-cols-2">
          <DropZone
            className="h-full" label="Add papers" hint="Drop PDFs here or press to choose. Several papers can be reviewed together."
            accept=".pdf,.zip,.tar,.tgz,.gz,.7z" icon={<FileText className="h-6 w-6" />}
            onFiles={(l) => upload(l, "auto")}
          />
          <div className="flex flex-col gap-2">
            <DropZone className="flex-1"
              label="Add supplementary files" hint="Zip archives, data, code, README, environment files."
              icon={<Paperclip className="h-6 w-6" />} disabled={papers.length === 0} disabledReason="Add a paper first."
              onFiles={(l) => upload(l, "supplement", papers.length === 1 ? papers[0] : suppPaper || undefined)}
            />
            {papers.length > 1 && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                Belongs to
                <select value={suppPaper} onChange={(e) => setSuppPaper(e.target.value)} className="min-w-0 flex-1 rounded-md border border-border bg-background px-2 py-1 text-sm text-foreground">
                  <option value="">Decide per file</option>
                  {papers.map((p) => <option key={p} value={p}>{p}</option>)}
                </select>
              </label>
            )}
          </div>
        </section>

        <div role="status" aria-live="polite" className="min-h-5 w-full text-sm text-muted-foreground">
          {uploading > 0 && <Loader2 aria-hidden="true" className="mr-1 inline h-4 w-4 animate-spin" />}
          {status}
        </div>

        <div className="w-full"><FileTable files={files} papers={papers} assigning={assigning} onAssign={assign} /></div>

        <section aria-label="Instruction" className="flex w-full flex-col gap-2">
          <label htmlFor="instruction" className="text-sm text-muted-foreground">
            {voiceUsed ? "This is what I understood" : "What should Verity look at? (optional)"}
          </label>
          <div className="flex items-start gap-2">
            <Textarea
              id="instruction" rows={3} className="font-[inherit]" value={instruction} placeholder="For example: check whether the headline result follows from the supplied data. Leave empty for a full review."
              onChange={(e) => setInstruction(e.target.value)}
            />
            <Button
              type="button" variant={recording ? "danger" : "outline"} size="icon" onClick={() => void toggleMic()}
              aria-pressed={recording} aria-label={recording ? "Stop recording" : "Record the instruction by voice"} title={recording ? "Stop recording" : "Speak the instruction"}
              className="h-11 w-11 shrink-0 rounded-full"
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
        </section>

        {noKeys && (
          <div className="flex w-full gap-2 rounded-lg border border-border bg-card p-3 text-sm">
            <TriangleAlert aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-[var(--v-warn)]" />
            <p className="m-0">
              <strong>No language-model key is configured on this server.</strong> Verity can still parse the paper and run its deterministic checks.
              Without a model it skips claim extraction, evidence mapping, the methodology audit and the written summaries.
            </p>
          </div>
        )}

        <section aria-label="Options" className="flex w-full flex-col gap-2">
          <Check id="no-llm" checked={noLlm} onChange={setNoLlm}>Run without a language model (ingestion and deterministic checks only)</Check>
          {hasCode && <Check id="no-code" checked={noCode} onChange={setNoCode} hint="Code and archives are otherwise executed in an isolated sandbox.">Do not run supplied code</Check>}
          {canSpeak && <Check id="speak-ack" checked={speakAck} onChange={setSpeakAck}>Say a short acknowledgement when the investigation starts</Check>}
        </section>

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

        <div className="flex w-full flex-col items-center gap-2">
          <Button size="lg" disabled={!!block || !invId} onClick={start} aria-describedby="start-reason" className="border-0">
            {starting && <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />}
            Start investigation
          </Button>
          <p id="start-reason" className="m-0 min-h-5 text-center text-xs text-muted-foreground">{block ?? ""}</p>
        </div>
      </main>
    </div>
  );
}
