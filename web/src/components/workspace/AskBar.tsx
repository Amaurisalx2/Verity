import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, Info, Loader2, Mic, Send, Square } from "lucide-react";
import { api, ApiError } from "@/api/client";
import type { AskAnswer } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { InvestigationViewState } from "@/state/investigation";
import { cn } from "@/lib/utils";
import type { AskVoice } from "./useAskVoice";
import { NO_ANSWER_NOTE, answerModeLabel, auditLink, exampleQuestions, locatorLabel, locatorPaper, splitRecordId } from "./present";

interface Turn { id: number; question: string; paper: string | null; answer?: AskAnswer; error?: string }

const HISTORY = 8;

function AnswerView({ turn, runId, papers, fallbackPaper }: { turn: Turn; runId: string; papers: string[]; fallbackPaper: string | null }) {
  const a = turn.answer;
  const chipClass = "inline-flex items-center gap-1 rounded-full border border-primary/50 px-2 py-0.5 font-mono text-xs text-primary no-underline hover:bg-primary/10";
  return (
    <li className="rounded-lg border border-border bg-card/60 p-3 text-sm" data-turn={turn.id}>
      <p className="m-0 font-semibold">{turn.question}{turn.paper ? <span className="font-normal text-muted-foreground"> · {turn.paper}</span> : null}</p>
      {!a && !turn.error ? (
        <p className="m-0 mt-1 flex items-center gap-1.5 text-muted-foreground" role="status"><Loader2 size={14} className="motion-safe:animate-spin" aria-hidden /> Reading the stored records…</p>
      ) : null}
      {turn.error ? <p className="m-0 mt-1 text-[#ff7a85]" role="alert">The Auditor could not answer: {turn.error}</p> : null}
      {a ? (
        <div className="mt-1 flex flex-col gap-1.5">
          {!a.can_answer ? (
            <p className="m-0 flex items-start gap-1.5 rounded-md bg-muted p-2 text-xs"><Info size={14} aria-hidden className="mt-0.5 shrink-0" /><span>{NO_ANSWER_NOTE}</span></p>
          ) : null}
          <p className="m-0 whitespace-pre-wrap">{a.answer}</p>
          {a.note ? <p className="m-0 text-xs text-muted-foreground"><span className="font-semibold">Note: </span>{a.note}</p> : null}
          {a.missing ? <p className="m-0 text-xs text-muted-foreground"><span className="font-semibold">Not in the review: </span>{a.missing}</p> : null}
          {a.finding_ids.length || a.locators.length ? (
            <p className="m-0 flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
              Sources
              {a.finding_ids.map((id) => {
                const { paperId, findingId } = splitRecordId(id);
                const pid = paperId ?? fallbackPaper ?? papers[0];
                return pid ? <Link key={id} to={auditLink(runId, pid, { findingId })} className={chipClass}>{id}<ExternalLink size={11} aria-hidden /></Link> : <span key={id} className="font-mono">{id}</span>;
              })}
              {a.locators.map((l) => {
                const pid = locatorPaper(l, papers, fallbackPaper ?? papers[0] ?? null);
                return pid ? <Link key={l} to={auditLink(runId, pid, { locator: l })} title={l} className={chipClass}>{locatorLabel(l)}<ExternalLink size={11} aria-hidden /></Link> : <span key={l} className="font-mono">{l}</span>;
              })}
            </p>
          ) : null}
          <p className="m-0"><Badge>{answerModeLabel(a.mode)}</Badge></p>
        </div>
      ) : null}
    </li>
  );
}

/** Ask the Auditor: questions are answered from the stored review only. History lives in this component. */
export function AskBar({ runId, state, paperFilter, voice, question: q, onQuestion: setQ }: {
  runId: string; state: InvestigationViewState; paperFilter: string | null; voice: AskVoice; question: string; onQuestion: (q: string) => void;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState(false);
  const next = useRef(1);
  const list = useRef<HTMLUListElement>(null);
  const draft = state.status === "draft" && !state.announced;

  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [turns]);

  const ask = async (question: string) => {
    const text = question.trim();
    if (!text || pending) return;
    const id = next.current++;
    setPending(true);
    setQ("");
    setTurns((t) => [...t, { id, question: text, paper: paperFilter }].slice(-HISTORY));
    try {
      const answer = await api.ask(runId, text, paperFilter);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, answer } : x)));
    } catch (e) {
      const msg = e instanceof ApiError ? (e.status === 401 ? "an access token is required" : e.message) : e instanceof TypeError ? "the server could not be reached" : String(e);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: msg } : x)));
    } finally {
      setPending(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); void ask(q); };
  const papers = state.paperOrder;

  return (
    <section aria-label="Ask the Auditor" className="flex flex-col gap-2 border-t border-border bg-background/95 px-3 py-3 sm:px-5">
      {turns.length ? (
        <ul ref={list} aria-label="Answers" className="m-0 flex max-h-[28vh] list-none flex-col gap-2 overflow-y-auto p-0">
          {turns.map((t) => <AnswerView key={t.id} turn={t} runId={runId} papers={papers} fallbackPaper={paperFilter} />)}
        </ul>
      ) : null}
      <div className="flex flex-wrap gap-1.5" aria-label="Example questions">
        {exampleQuestions(state).map((x) => (
          <button key={x} type="button" disabled={pending || draft} onClick={() => void ask(x)}
            className="cursor-pointer rounded-full border border-border bg-transparent px-2.5 py-1 text-xs text-foreground hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50">
            {x}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="flex items-center gap-2">
        <label htmlFor="ask-input" className="sr-only">Ask the Auditor a question about this review</label>
        <Input id="ask-input" value={q} onChange={(e) => setQ(e.target.value)} disabled={draft} autoComplete="off"
          placeholder={draft ? "Questions are possible once the review has started" : paperFilter ? `Ask the Auditor about ${paperFilter}…` : "Ask the Auditor about this review…"} />
        {voice.available ? (
          <Button type="button" variant="outline" size="icon" onClick={() => void voice.toggle()} disabled={voice.transcribing || draft} aria-pressed={voice.recording}
            aria-label={voice.recording ? "Stop recording" : "Record the question by voice"} title={voice.recording ? "Stop recording" : "Speak the question"}>
            {voice.transcribing ? <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden /> : voice.recording ? <Square size={16} aria-hidden /> : <Mic size={16} aria-hidden />}
          </Button>
        ) : null}
        <Button type="submit" disabled={!q.trim() || pending || draft} className="text-primary-foreground!">
          {pending ? <Loader2 size={16} className="motion-safe:animate-spin" aria-hidden /> : <Send size={16} aria-hidden />}
          Ask
        </Button>
      </form>
      {voice.recording || voice.transcribing || voice.message ? (
        <p className={cn("m-0 text-xs", voice.message && !voice.recording ? "text-muted-foreground" : "text-primary")} role="status">
          {voice.recording ? `Listening. Press the stop button when you are done.${voice.caption ? ` “${voice.caption}”` : ""}` : voice.transcribing ? "Transcribing…" : voice.message}
        </p>
      ) : null}
      <p className="m-0 text-xs text-muted-foreground">Answers come only from the stored review records; where the review does not contain something, the answer says so.</p>
    </section>
  );
}
