import { useRef, useState } from "react";
import { api } from "@/api/client";
import { transcribeRecording } from "@/components/landing/voiceFlow";
import { useSpeechRecognition } from "@/hooks/useSpeechRecognition";
import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";

export interface AskVoice {
  /** There is some way to capture speech in this browser. Text input always works regardless. */
  available: boolean;
  recording: boolean;
  transcribing: boolean;
  level: number;
  bands: number[];
  message: string | null;
  caption: string;
  toggle: () => Promise<void>;
}

/**
 * Optional voice input for the Ask bar: the microphone is recorded (the level drives the sphere) and transcribed on the
 * server when speech-to-text is configured, otherwise by the browser's recognition; the text lands in the input for the
 * user to check before sending. With neither, the user is told to type.
 */
export function useAskVoice(o: { investigationId: string | undefined; sttConfigured: boolean | undefined; onText: (text: string) => void }): AskVoice {
  const speech = useSpeechRecognition();
  const [transcribing, setTranscribing] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const speechStop = useRef<Promise<string> | null>(null);
  const speechOn = useRef(false);

  const finish = async (blob: Blob | null) => {
    setTranscribing(true);
    try {
      const browserText = speechStop.current ? await speechStop.current : "";
      speechStop.current = null;
      const out = await transcribeRecording({ blob, investigationId: o.investigationId, serverStt: o.sttConfigured, transcribe: api.transcribe, browserText });
      if (out.text) {
        o.onText(out.text);
        setMessage(out.via === "browser" ? "Transcribed by your browser's speech recognition. Please check it before sending." : "Please check the transcript before sending.");
      } else setMessage(out.message);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    } finally {
      setTranscribing(false);
    }
  };

  const recorder = useVoiceRecorder((blob) => { void finish(blob); });
  const recording = recorder.status === "recording" || (speech.listening && !recorder.supported);

  const toggle = async () => {
    if (recorder.status === "recording") {
      speechStop.current = speechOn.current ? speech.stop() : null;
      speechOn.current = false;
      recorder.stop();
      return;
    }
    if (speech.listening) {
      speechOn.current = false;
      const text = (await speech.stop()).trim();
      if (text) { o.onText(text); setMessage("Transcribed by your browser's speech recognition. Please check it before sending."); }
      else setMessage("No speech was recognised. You can type the question instead.");
      return;
    }
    setMessage(null);
    const useBrowser = speech.supported && o.sttConfigured !== true;
    if (recorder.supported) {
      if (!(await recorder.start())) return;
      if (useBrowser) speechOn.current = speech.start();
    } else if (speech.supported) {
      speechOn.current = speech.start();
      if (!speechOn.current) setMessage("Voice is unavailable here. You can type the question instead.");
    } else setMessage("Voice is unavailable here. You can type the question instead.");
  };

  return {
    available: recorder.supported || speech.supported,
    recording, transcribing,
    level: recorder.status === "recording" ? recorder.level : 0,
    bands: recorder.bands,
    message: recorder.message ?? message ?? speech.error,
    caption: speech.listening ? [speech.text, speech.interim].filter(Boolean).join(" ") : "",
    toggle,
  };
}
