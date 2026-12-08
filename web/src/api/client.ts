import type {
  CheckDetail, CheckResult, ClaimWithVerdict, CollectionPayload, DataWindow, Dossier, EvidenceGraph, Finding,
  FindingDetail, Health, PaperRow, RerunResponse, ResolveResult, RunInfo, RunStatus, StartRunRequest,
  StartRunResponse, AskAnswer, ImpactInfo, InvestigationFile, InvestigationState, ReviewFlag, ShareInfo,
  StartInvestigation, Transcript,
} from "./types";

const TOKEN_KEY = "verity_token";
/** The access token for servers started with VERITY_TOKEN (kept in this browser only). */
export const auth = {
  get: () => (typeof localStorage === "undefined" ? null : localStorage.getItem(TOKEN_KEY)),
  set: (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
};
/** URLs the browser loads directly (files, page images, downloads) cannot carry a header, so the token goes in the query. */
const withToken = (url: string): string => {
  const t = auth.get();
  return t ? `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(t)}` : url;
};
const authHeaders = (): Record<string, string> => {
  const t = auth.get();
  return t ? { Authorization: `Bearer ${t}` } : {};
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { ...init, headers: { ...authHeaders(), ...(init?.headers as Record<string, string> | undefined) } });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const q = (params: Record<string, string | number | undefined | null>) => {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  const s = sp.toString();
  return s ? `?${s}` : "";
};
const e = encodeURIComponent;
const paper = (run: string, pid: string) => `/api/runs/${e(run)}/papers/${e(pid)}`;

export const api = {
  health: () => request<Health>("/api/health"),
  runs: () => request<RunInfo[]>("/api/runs"),
  startRun: (body: StartRunRequest) =>
    request<StartRunResponse>("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  uploadRun: (file: File, opts: { no_code: boolean; no_llm: boolean; cheap: boolean; papers: string }) => {
    const fd = new FormData();
    fd.set("file", file);
    for (const [k, v] of Object.entries(opts)) fd.set(k, String(v));
    return request<StartRunResponse>("/api/runs/upload", { method: "POST", body: fd });
  },
  runStatus: (run: string) => request<RunStatus>(`/api/runs/${e(run)}`),
  papers: (run: string, sort?: "paper_id" | "discrepancies" | "coverage") => request<PaperRow[]>(`/api/runs/${e(run)}/papers${q({ sort })}`),
  dossier: (run: string, pid: string) => request<Dossier>(`${paper(run, pid)}/dossier`),
  claims: (run: string, pid: string) => request<ClaimWithVerdict[]>(`${paper(run, pid)}/claims`),
  findings: (run: string, pid: string, f: { class?: string; severity?: string; claim_id?: string; status?: string } = {}) =>
    request<Finding[]>(`${paper(run, pid)}/findings${q(f)}`),
  finding: (run: string, pid: string, fid: string) => request<FindingDetail>(`${paper(run, pid)}/findings/${e(fid)}`),
  graph: (run: string, pid: string) => request<EvidenceGraph>(`${paper(run, pid)}/graph`),
  checks: (run: string, pid: string) => request<CheckResult[]>(`${paper(run, pid)}/checks`),
  check: (run: string, pid: string, cid: string) => request<CheckDetail>(`${paper(run, pid)}/checks/${e(cid)}`),
  resolve: (run: string, locator: string) => request<ResolveResult>(`/api/resolve${q({ run_id: run, locator })}`),
  dataRows: (run: string, pid: string, path: string, offset: number, limit = 200) =>
    request<DataWindow>(`${paper(run, pid)}/data${q({ path, offset, limit })}`),
  collection: (run: string) => request<CollectionPayload>(`/api/runs/${e(run)}/collection`),
  rerun: (run: string, pid: string, stage: string) =>
    request<RerunResponse>(`${paper(run, pid)}/stages/${e(stage)}/rerun`, { method: "POST" }),
  // investigations (draft, files, start), Ask the Auditor, voice, impact flags
  createInvestigation: (name?: string) =>
    request<{ investigation_id: string }>("/api/investigations", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name ?? null }) }),
  addFiles: (inv: string, files: File[], opts: { paper_id?: string; role?: "auto" | "paper" | "supplement" } = {}) => {
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    fd.set("paper_id", opts.paper_id ?? "");
    fd.set("role", opts.role ?? "auto");
    return request<InvestigationFile[]>(`/api/investigations/${e(inv)}/files`, { method: "POST", body: fd });
  },
  assignFile: (inv: string, fileId: string, paper_id: string) =>
    request<InvestigationFile>(`/api/investigations/${e(inv)}/files/${e(fileId)}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ paper_id }) }),
  investigation: (inv: string) => request<InvestigationState>(`/api/investigations/${e(inv)}`),
  startInvestigation: (inv: string, body: Partial<StartInvestigation>) =>
    request<InvestigationState>(`/api/investigations/${e(inv)}/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  resume: (run: string) => request<StartRunResponse>(`/api/runs/${e(run)}/resume`, { method: "POST" }),
  ask: (run: string, question: string, paper_id?: string | null) =>
    request<AskAnswer>(`/api/runs/${e(run)}/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, paper_id: paper_id ?? null }) }),
  transcribe: (audio: Blob, investigation_id?: string) => {
    const fd = new FormData();
    fd.set("audio", audio, "speech.webm");
    fd.set("investigation_id", investigation_id ?? "");
    return request<Transcript>("/api/voice/transcribe", { method: "POST", body: fd });
  },
  impact: (run: string, pid: string, source: string) => request<ImpactInfo>(`${paper(run, pid)}/impact${q({ source })}`),
  flags: (run: string, pid: string) => request<ReviewFlag[]>(`${paper(run, pid)}/flags`),
  flag: (run: string, pid: string, source: string, reason: string) =>
    request<ReviewFlag>(`${paper(run, pid)}/flags`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ source, reason }) }),
  share: (run: string) => request<ShareInfo>(`/api/runs/${e(run)}/share`, { method: "POST" }),
  // URLs the browser loads directly
  fileUrl: (run: string, pid: string, path: string) => withToken(`${paper(run, pid)}/file${q({ path })}`),
  pageUrl: (run: string, pid: string, n: number, dpi = 110, file?: string) => withToken(`${paper(run, pid)}/page/${n}.png${q({ dpi, file })}`),
  dossierMdUrl: (run: string, pid: string) => withToken(`${paper(run, pid)}/dossier.md`),
  dossierHtmlUrl: (run: string, pid: string) => withToken(`${paper(run, pid)}/dossier.html`),
  dossierPdfUrl: (run: string, pid: string) => withToken(`${paper(run, pid)}/dossier.pdf`),
  dossierDocxUrl: (run: string, pid: string) => withToken(`${paper(run, pid)}/dossier.docx`),
  collectionPdfUrl: (run: string) => withToken(`/api/runs/${e(run)}/collection/summary.pdf`),
  collectionDocxUrl: (run: string) => withToken(`/api/runs/${e(run)}/collection/summary.docx`),
  exportUrl: (run: string) => withToken(`/api/runs/${e(run)}/export.zip`),
  /** Event stream URL; EventSource cannot set headers, so the token travels in the query string. `after` resumes. */
  eventsUrl: (run: string, after = 0, replay?: { speed: number }) =>
    `/api/runs/${e(run)}/events${q({ after: after || undefined, token: auth.get(), replay: replay ? "true" : undefined, speed: replay?.speed })}`,
};
