import { useState, type ReactNode } from "react";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { api } from "../../api/client";
import { ApiError } from "../../api/client";
import { CitationChip } from "../CitationChip";
import { barWidth, kvRows, locatorFragment, OUTCOME_LABEL, tokenizeLocators, type BarRow } from "./logic";
import "./paper.css";

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return `${e.status}: ${e.message}`;
  return e instanceof Error ? e.message : String(e);
}

/** Explicit loading / error states for a query; children render only with data. */
export function Async<T>({ q, what, children }: { q: UseQueryResult<T>; what: string; children: (data: T) => ReactNode }) {
  if (q.isPending) return <p role="status" className="muted">Loading {what}…</p>;
  if (q.isError)
    return (
      <div role="alert" className="card paper-error">
        <strong>Could not load {what}.</strong> <span>{errorText(q.error)}</span>{" "}
        <button type="button" onClick={() => void q.refetch()}>Retry</button>
      </div>
    );
  return <>{children(q.data)}</>;
}

const SEV_TONE: Record<string, string> = { critical: "bad", high: "bad", medium: "warn", low: "neutral", info: "neutral" };
const SEV_ICON: Record<string, string> = { critical: "⬣", high: "▲", medium: "◆", low: "●", info: "ℹ" };
export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span className={`badge ${SEV_TONE[severity] ?? "neutral"}`}>
      <span aria-hidden="true">{SEV_ICON[severity] ?? "●"} </span>Severity: {severity}
    </span>
  );
}

const VERDICT_TONE: Record<string, [string, string]> = {
  Verified: ["ok", "✓"],
  Contradicted: ["bad", "✗"],
  "Cannot be assessed": ["neutral", "?"],
};
/** `qualified`: verified, but only with qualifications (shown in amber so it is not read as a clean pass). */
export function VerdictBadge({ verdict, qualified = false }: { verdict: string; qualified?: boolean }) {
  const [tone, icon] = qualified ? ["warn", "◐"] : (VERDICT_TONE[verdict] ?? ["neutral", "?"]);
  return (
    <span className={`badge ${tone}`}>
      <span aria-hidden="true">{icon} </span>
      {verdict}{qualified ? ", with qualifications" : ""}
    </span>
  );
}

const OUTCOME: Record<string, [string, string]> = { pass: ["ok", "✓"], fail: ["bad", "✗"], error: ["bad", "!"], not_run: ["neutral", "○"], not_applicable: ["neutral", "–"] };
export function OutcomeBadge({ outcome }: { outcome: string }) {
  const [tone, icon] = OUTCOME[outcome] ?? ["neutral", "?"];
  return (
    <span className={`badge ${tone}`}>
      <span aria-hidden="true">{icon} </span>
      {OUTCOME_LABEL[outcome] ?? outcome}
    </span>
  );
}

const REC_TONE: Record<string, [string, string]> = {
  Accept: ["ok", "✓"],
  "Minor revision": ["warn", "◐"],
  "Major revision": ["bad", "▲"],
  Reject: ["bad", "✗"],
};
export function RecommendationBadge({ label }: { label: string }) {
  const [tone, icon] = REC_TONE[label] ?? ["neutral", "?"];
  return (
    <span className={`badge ${tone} rec-badge`}>
      <span aria-hidden="true">{icon} </span>
      {label}
    </span>
  );
}

/** Text with canonical locator tokens turned into citation chips. Everything is a React text node. */
export function LinkedText({ text }: { text: string }) {
  return (
    <>
      {tokenizeLocators(text).map((t, i) =>
        t.kind === "text" ? (
          <span key={i}>{t.text}</span>
        ) : (
          <CitationChip key={i} citation={{ locator: t.locator }}>
            {locatorFragment(t.locator)}
          </CitationChip>
        ),
      )}
    </>
  );
}

/** Bars with the number on every bar and a plain list underneath as the text equivalent. */
export function Bars({ title, rows }: { title: string; rows: BarRow[] }) {
  return (
    <figure className="bars">
      <figcaption>{title}</figcaption>
      <ul>
        {rows.map((r) => (
          <li key={r.label}>
            <span className="bar-label">{r.label}</span>
            <span className="bar-track" aria-hidden="true">
              <span className="bar-fill" style={{ width: `${barWidth(r.value, r.max)}%` }} />
            </span>
            <span className="bar-num">{r.max !== undefined ? `${r.value} / ${r.max}` : r.value}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

export function KvTable({ title, data }: { title: string; data: Record<string, unknown> | null | undefined }) {
  const rows = kvRows(data);
  return (
    <div className="pp-kv">
      <h5>{title}</h5>
      {rows.length === 0 ? (
        <p className="muted">None recorded.</p>
      ) : (
        <dl>
          {rows.map((r) => (
            <div key={r.key}>
              <dt>{r.key}</dt>
              <dd><LinkedText text={r.value} /></dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

/** Artifact paths of a check; the text is fetched through api.check when one is opened. */
export function ArtifactList({ runId, paperId, checkId, artifacts }: { runId: string; paperId: string; checkId: string; artifacts: string[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["check", runId, paperId, checkId], queryFn: () => api.check(runId, paperId, checkId), enabled: open !== null });
  if (artifacts.length === 0) return <p className="muted">No artifacts.</p>;
  return (
    <div className="artifacts">
      <h5>Artifacts</h5>
      <ul>
        {artifacts.map((p) => (
          <li key={p}>
            <button type="button" aria-expanded={open === p} onClick={() => setOpen(open === p ? null : p)}>
              {open === p ? "Hide" : "Show"} <code>{p}</code>
            </button>
            {open === p ? (
              q.isPending ? (
                <p role="status" className="muted">Loading artifact…</p>
              ) : q.isError ? (
                <p role="alert" className="paper-error">Could not load artifact. {errorText(q.error)}</p>
              ) : p in q.data.artifacts ? (
                <pre tabIndex={0} aria-label={`Contents of ${p}`}>{q.data.artifacts[p]}</pre>
              ) : (
                <p className="muted">Artifact text is not available from the server.</p>
              )
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}
