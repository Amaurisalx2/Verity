import { ApiError } from "@/api/client";

export interface TranscriptOutcome {
  text: string;
  via: "server" | "browser" | "none";
  /** A plain statement for the user when something was unavailable or failed. */
  message: string | null;
}

const UNAVAILABLE = "Voice transcription is not available here. You can type the instruction instead.";

/**
 * Turn a recording into text. The server provider is tried when it may exist; if it answers 503 (none configured) or
 * fails, the live browser recognition text is used when there is any. Otherwise the user is told to type.
 */
export async function transcribeRecording(o: {
  blob: Blob | null;
  investigationId?: string;
  serverStt: boolean | undefined;
  transcribe: (b: Blob, id?: string) => Promise<{ text: string }>;
  browserText: string;
}): Promise<TranscriptOutcome> {
  const browser = o.browserText.trim();
  let message: string | null = null;
  if (o.blob && o.serverStt !== false) {
    try {
      const r = await o.transcribe(o.blob, o.investigationId);
      const text = r.text.trim();
      if (text) return { text, via: "server", message: null };
      message = "No speech was recognised in the recording.";
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) throw err;
      if (!(err instanceof ApiError && err.status === 503)) message = `Transcription failed: ${err instanceof Error ? err.message : String(err)}.`;
    }
  }
  if (browser) return { text: browser, via: "browser", message: null };
  return { text: "", via: "none", message: message ?? UNAVAILABLE };
}
