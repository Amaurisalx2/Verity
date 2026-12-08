import { useQuery } from "@tanstack/react-query";
import { ApiError, api } from "../../api/client";
import type { ResolveResult } from "../../api/types";
import { locatorPaperId, useActiveLocator, type CitationRef } from "../../state/ActiveLocator";
import { CodeView } from "./CodeView";
import { DataView } from "./DataView";
import { PdfView } from "./PdfView";
import "./explorer.css";

const ROLE_LABEL: Record<NonNullable<CitationRef["role"]>, string> = {
  supports: "supports",
  contradicts: "contradicts",
  context: "context",
  computation: "computation",
};

export function EvidenceExplorer({ runId, paperId }: { runId: string; paperId: string }) {
  const { active, siblings, setActive } = useActiveLocator();
  const list = active && !siblings.some((s) => s.locator === active.locator) ? [active, ...siblings] : siblings;

  return (
    <section className="explorer card" aria-label="Evidence Explorer">
      <h2>Evidence Explorer</h2>
      {list.length > 1 ? (
        <nav aria-label="Citations of this finding">
          <ul className="cite-list">
            {list.map((c, i) => {
              const isActive = c.locator === active?.locator;
              return (
                <li key={`${c.locator}-${i}`}>
                  <button
                    type="button"
                    className={`chip cite${isActive ? " active" : ""}`}
                    aria-pressed={isActive}
                    aria-current={isActive ? "true" : undefined}
                    title={c.locator}
                    onClick={() => setActive(c, list)}
                  >
                    <span className="mark">{isActive ? "\u25B6" : `${i + 1}.`}</span>
                    {c.role ? <span className="role">{ROLE_LABEL[c.role]}</span> : null}
                    {c.label ?? c.locator.split("#")[1] ?? c.locator}
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>
      ) : null}
      {active ? (
        <>
          <div>
            {active.role ? <span className="badge neutral">{ROLE_LABEL[active.role]}</span> : null}{" "}
            <code className="active-locator" data-testid="active-locator">{active.locator}</code>
          </div>
          <Resolved runId={runId} paperId={paperId} citation={active} />
        </>
      ) : (
        <p className="state" role="status">
          Nothing selected. Click a citation chip, a finding or an evidence graph node and the cited source (paragraph, table cell,
          figure, code lines or data cell) appears here, highlighted.
        </p>
      )}
    </section>
  );
}

function ErrorState({ title, detail, locator }: { title: string; detail: string; locator: string }) {
  return (
    <div className="state error" role="alert">
      <p className="err-title">{title}</p>
      <p>{detail}</p>
      <p>Locator: <code>{locator}</code></p>
    </div>
  );
}

function Resolved({ runId, paperId, citation }: { runId: string; paperId: string; citation: CitationRef }) {
  const q = useQuery({
    queryKey: ["resolve", runId, citation.locator],
    queryFn: () => api.resolve(runId, citation.locator),
    retry: false,
    staleTime: 5 * 60_000,
  });
  if (q.isPending) return <p className="muted" role="status">Resolving locator...</p>;
  if (q.isError) {
    const e = q.error;
    const status = e instanceof ApiError ? `HTTP ${e.status}` : "Request failed";
    return <ErrorState title={`Could not resolve the locator (${status})`} detail={e.message} locator={citation.locator} />;
  }
  return <Source runId={runId} paperId={locatorPaperId(citation.locator) || paperId} result={q.data} citation={citation} />;
}

function Source({ runId, paperId, result, citation }: { runId: string; paperId: string; result: ResolveResult; citation: CitationRef }) {
  const kind = result.locator.kind;
  const label = citation.role ?? result.unit_kind ?? kind;
  let body: React.ReactNode;

  if (kind === "code") {
    body = result.file_text != null
      ? <CodeView file={result.file} text={result.file_text} lineStart={result.line_start} lineEnd={result.line_end} />
      : <ErrorState title="The resolved code locator has no file text" detail="The server returned no file_text." locator={citation.locator} />;
  } else if (kind === "data_cell") {
    body = result.data
      ? <DataView runId={runId} paperId={paperId} file={result.file} initial={result.data} row={result.data_row} col={result.data_col} />
      : <ErrorState title="The resolved data locator has no data window" detail="The server returned no data." locator={citation.locator} />;
  } else if (result.file.toLowerCase().endsWith(".pdf")) {
    body = (
      <PdfView
        runId={runId}
        paperId={paperId}
        file={result.file}
        boxes={result.bboxes}
        page={result.page}
        pageWidth={result.page_width}
        label={label}
      />
    );
  } else {
    body = <ErrorState title="No page view for this source" detail={`${result.file} is not a PDF.`} locator={citation.locator} />;
  }

  return (
    <>
      {citation.quote ? (
        <figure style={{ margin: 0 }}>
          <figcaption className="muted">Quote in the citation</figcaption>
          <blockquote className="quote">{citation.quote}</blockquote>
        </figure>
      ) : null}
      {body}
      {kind !== "code" && kind !== "data_cell" ? (
        <figure style={{ margin: 0 }}>
          <figcaption className="muted">Exact source text{result.unit_kind ? ` (${result.unit_kind})` : ""}</figcaption>
          <pre className="unit-text">{result.text || "(no text)"}</pre>
        </figure>
      ) : kind === "data_cell" && result.text ? (
        <p className="muted">Cited value: <code>{result.text}</code></p>
      ) : null}
    </>
  );
}
