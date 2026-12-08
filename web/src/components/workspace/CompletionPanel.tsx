import { useState } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { Check, Copy, Download, FileText, Layers, Loader2, Share2 } from "lucide-react";
import { api } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { InvestigationViewState } from "@/state/investigation";
import { auditLink, shareLink } from "./present";

function SharePanel({ runId }: { runId: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      const info = await api.share(runId);
      setUrl(shareLink(window.location.href, info.share_token));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const copy = async () => {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setError("Copying was blocked by the browser. Select the link and copy it manually.");
    }
  };

  return (
    <div className="contents">
      <Button type="button" variant="outline" size="sm" onClick={() => void create()} disabled={busy}>
        {busy ? <Loader2 size={14} className="motion-safe:animate-spin" aria-hidden /> : <Share2 size={14} aria-hidden />}
        {url ? "Create a new read-only link" : "Share (read-only link)"}
      </Button>
      {url ? (
        <div className="flex w-full basis-full items-center gap-2">
          <input readOnly value={url} aria-label="Read-only share link" onFocus={(e) => e.currentTarget.select()}
            className="min-w-0 flex-1 rounded-md border border-border bg-muted px-2 py-1.5 font-mono text-xs text-foreground" />
          <Button type="button" variant="outline" size="sm" onClick={() => void copy()}>
            {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
      ) : null}
      {error ? <p role="alert" className="m-0 w-full basis-full text-xs text-[#ff7a85]">{error}</p> : null}
    </div>
  );
}

/** Shown when the investigation is done: one summary per paper from `dossier.generated`, and the ways onward. */
export function CompletionPanel({ state, runId }: { state: InvestigationViewState; runId: string }) {
  const reduce = useReducedMotion();
  const ids = state.paperOrder;
  return (
    <motion.div initial={reduce ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduce ? 0 : 0.4 }}>
      <Card aria-label="Dossier summary" role="region">
        <CardHeader>
          <CardTitle className="text-base">Investigation complete</CardTitle>
          <p className="m-0 text-xs text-muted-foreground">
            An automated review: findings are discrepancies in the reported material, not determinations about the authors.
          </p>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {ids.map((pid) => {
            const p = state.papers[pid];
            const o = p.outcome;
            const limited = p.parsed && (p.parsed.quality !== "full" || p.parsed.limitations.length > 0);
            return (
              <div key={pid} className="rounded-lg border border-border bg-background/50 p-3" data-paper={pid}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-semibold">{pid}</span>
                  <Button asChild size="sm" className="text-primary-foreground!">
                    <Link to={auditLink(runId, pid)}><FileText size={14} aria-hidden /> Open dossier</Link>
                  </Button>
                </div>
                {o ? (
                  <dl className="m-0 mt-2 grid grid-cols-3 gap-2 text-sm">
                    <div><dt className="text-xs text-muted-foreground">Recommendation</dt><dd className="m-0 font-semibold">{o.recommendation || "none"}</dd></div>
                    <div><dt className="text-xs text-muted-foreground">Confidence</dt><dd className="m-0 font-semibold">{o.confidence || "not stated"}</dd></div>
                    <div><dt className="text-xs text-muted-foreground">Verified findings</dt><dd className="m-0 font-semibold">{o.verified_findings} <span className="font-normal text-muted-foreground">({o.discrepancies} discrepanc{o.discrepancies === 1 ? "y" : "ies"})</span></dd></div>
                  </dl>
                ) : (
                  <p className="m-0 mt-2 text-sm text-muted-foreground">No recommendation was recorded for this paper.</p>
                )}
                <p className="m-0 mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                  <span>Export dossier:</span>
                  <a href={api.dossierPdfUrl(runId, pid)} download>PDF report</a>
                  <a href={api.dossierDocxUrl(runId, pid)} download>Word document</a>
                  <a href={api.dossierMdUrl(runId, pid)} download>Markdown</a>
                </p>
                {limited ? <p className="m-0 mt-2 text-xs text-[#f5b84a]">This paper was parsed with limitations, so the review may be incomplete.</p> : null}
              </div>
            );
          })}
          <div className="flex flex-wrap items-start gap-2">
            {ids.length > 1 ? (
              <Button asChild variant="outline" size="sm" className="no-underline">
                <Link to={`/run/${encodeURIComponent(runId)}/collection`}><Layers size={14} aria-hidden /> Collection</Link>
              </Button>
            ) : null}
            <Button asChild variant="outline" size="sm" className="no-underline">
              <a href={api.exportUrl(runId)} download><Download size={14} aria-hidden /> Export everything (.zip)</a>
            </Button>
            <SharePanel runId={runId} />
          </div>
          <p className="m-0 text-xs text-muted-foreground">Follow-up questions still work: use the Ask the Auditor bar below.</p>
        </CardContent>
      </Card>
    </motion.div>
  );
}
