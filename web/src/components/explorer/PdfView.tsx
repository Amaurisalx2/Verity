import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import * as pdfjs from "pdfjs-dist";
import workerSrc from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { api } from "../../api/client";
import type { BBox } from "../../api/types";
import { bboxToCss, boxesOnPage, clampZoom, fitScale, pagesOfBoxes } from "./geometry";

pdfjs.GlobalWorkerOptions.workerSrc = workerSrc;

export interface PdfViewProps {
  runId: string;
  paperId: string;
  /** manifest-relative PDF path */
  file: string;
  boxes: BBox[];
  /** locator page, used when there are no boxes */
  page: number | null | undefined;
  pageWidth: number | null | undefined;
  /** text label for the highlights (role or unit kind) */
  label: string;
}

const FALLBACK_DPI = 110;

/** One PDF page with highlight rectangles; falls back to the server-rendered page image when pdf.js fails. */
export function PdfView({ runId, paperId, file, boxes, page, pageWidth, label }: PdfViewProps) {
  const pages = useMemo(() => pagesOfBoxes(boxes, page), [boxes, page]);
  const [pageIdx, setPageIdx] = useState(0);
  const pageNo = pages[Math.min(pageIdx, pages.length - 1)];
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const scrollRef = useRef<HTMLDivElement>(null);
  const [avail, setAvail] = useState(0);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [ptsWidth, setPtsWidth] = useState<number | null>(null);
  const [imgNatural, setImgNatural] = useState<number | null>(null);
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => setPageIdx(0), [boxes, page]);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const measure = () => setAvail(Math.max(0, el.clientWidth - 18));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const url = api.fileUrl(runId, paperId, file);
  useEffect(() => {
    let cancelled = false;
    setDoc(null);
    setFailed(null);
    const task = pdfjs.getDocument({ url });
    task.promise.then(
      (d) => (cancelled ? void d.destroy() : setDoc(d)),
      (e: unknown) => !cancelled && setFailed(e instanceof Error ? e.message : String(e)),
    );
    return () => {
      cancelled = true;
      void task.destroy();
    };
  }, [url]);

  const widthPts = pageWidth ?? ptsWidth ?? (imgNatural ? (imgNatural * 72) / FALLBACK_DPI : null);
  const scale = zoom === "fit" ? fitScale(avail, widthPts ?? 612) : zoom;
  const renderedWidth = widthPts ? widthPts * scale : null;

  const step = (f: number) => setZoom(clampZoom((zoom === "fit" ? scale : zoom) * f));
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "+" || e.key === "=") step(1.2);
    else if (e.key === "-") step(1 / 1.2);
    else if (e.key === "0") setZoom("fit");
  };

  return (
    <div>
      <div className="toolbar" role="toolbar" aria-label="PDF page controls">
        <button type="button" onClick={() => step(1 / 1.2)} aria-label="Zoom out">-</button>
        <button type="button" onClick={() => step(1.2)} aria-label="Zoom in">+</button>
        <button type="button" onClick={() => setZoom("fit")} aria-pressed={zoom === "fit"}>Fit width</button>
        <span className="muted" aria-live="polite">{Math.round(scale * 100)}% zoom</span>
        {pages.length > 1 ? (
          <label>
            Page{" "}
            <select value={pageIdx} onChange={(e) => setPageIdx(Number(e.target.value))}>
              {pages.map((p, i) => <option key={p} value={i}>{p}</option>)}
            </select>
          </label>
        ) : <span className="muted">Page {pageNo}</span>}
        {failed ? <span className="badge warn" role="status">pdf.js failed ({failed}); showing server image</span> : null}
      </div>
      <div className="pdf-scroll" ref={scrollRef} tabIndex={0} onKeyDown={onKey} aria-label="PDF page. Press plus, minus or 0 to zoom or fit.">
        {failed ? (
          imgFailed ? (
            <p className="state error" role="alert"><span className="err-title">Page image could not be loaded.</span> {file}, page {pageNo}</p>
          ) : (
            <div className="pdf-page" style={renderedWidth ? { width: renderedWidth } : undefined}>
              <img
                src={api.pageUrl(runId, paperId, pageNo, FALLBACK_DPI, file)}
                alt={`Page ${pageNo} of ${file}`}
                style={renderedWidth ? { width: renderedWidth } : undefined}
                onLoad={(e) => setImgNatural(e.currentTarget.naturalWidth)}
                onError={() => setImgFailed(true)}
              />
              <Highlights boxes={boxes} pageNo={pageNo} pageWidth={widthPts} renderedWidth={renderedWidth} label={label} />
            </div>
          )
        ) : doc ? (
          <PdfCanvas doc={doc} pageNo={pageNo} scale={scale} onSize={setPtsWidth} onError={setFailed}>
            <Highlights boxes={boxes} pageNo={pageNo} pageWidth={widthPts} renderedWidth={renderedWidth} label={label} />
          </PdfCanvas>
        ) : <p className="muted" role="status">Loading PDF...</p>}
      </div>
    </div>
  );
}

function PdfCanvas({ doc, pageNo, scale, onSize, onError, children }: {
  doc: PDFDocumentProxy; pageNo: number; scale: number; onSize: (w: number) => void; onError: (m: string) => void; children: React.ReactNode;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);
  useEffect(() => {
    let cancelled = false;
    let task: { cancel: () => void; promise: Promise<unknown> } | null = null;
    (async () => {
      const pg = await doc.getPage(pageNo);
      if (cancelled) return;
      const base = pg.getViewport({ scale: 1 });
      onSize(base.width);
      const vp = pg.getViewport({ scale });
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.floor(vp.width * ratio);
      canvas.height = Math.floor(vp.height * ratio);
      canvas.style.width = `${vp.width}px`;
      canvas.style.height = `${vp.height}px`;
      setDims({ w: vp.width, h: vp.height });
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("no 2d canvas context");
      task = pg.render({ canvasContext: ctx, viewport: vp, transform: ratio !== 1 ? [ratio, 0, 0, ratio, 0, 0] : undefined });
      await task.promise;
    })().catch((e: unknown) => {
      if (cancelled || (e instanceof Error && e.name === "RenderingCancelledException")) return;
      onError(e instanceof Error ? e.message : String(e));
    });
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, pageNo, scale, onSize, onError]);
  return (
    <div className="pdf-page" style={dims ? { width: dims.w, height: dims.h } : undefined}>
      <canvas ref={canvasRef} aria-label={`Rendered page ${pageNo}`} role="img" />
      {children}
    </div>
  );
}

function Highlights({ boxes, pageNo, pageWidth, renderedWidth, label }: {
  boxes: BBox[]; pageNo: number; pageWidth: number | null; renderedWidth: number | null; label: string;
}) {
  const first = useRef<HTMLDivElement>(null);
  const onPage = boxesOnPage(boxes, pageNo);
  const key = onPage.map((b) => b.index).join(",") + "|" + Math.round(renderedWidth ?? 0);
  useEffect(() => {
    first.current?.scrollIntoView?.({ block: "center", inline: "center", behavior: "smooth" });
  }, [key, pageNo]);
  if (!pageWidth || !renderedWidth) return null;
  return (
    <>
      {onPage.map(({ box, index }, i) => {
        const r = bboxToCss(box, pageWidth, renderedWidth);
        const text = `${label} ${index + 1} of ${boxes.length} (page ${box.page})`;
        return (
          <div
            key={index}
            ref={i === 0 ? first : undefined}
            className="hl"
            role="img"
            aria-label={text}
            title={text}
            style={{ left: r.left, top: r.top, width: r.width, height: r.height }}
          >
            <span className="hl-label">{label} {index + 1}</span>
          </div>
        );
      })}
    </>
  );
}
