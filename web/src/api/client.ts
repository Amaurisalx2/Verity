import type {
  CheckDetail, CheckResult, ClaimWithVerdict, CollectionPayload, DataWindow, Dossier, EvidenceGraph, Finding,
  FindingDetail, Health, PaperRow, RerunResponse, ResolveResult, RunInfo, RunStatus, StartRunRequest,
  StartRunResponse,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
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
  // URLs the browser loads directly
  fileUrl: (run: string, pid: string, path: string) => `${paper(run, pid)}/file${q({ path })}`,
  pageUrl: (run: string, pid: string, n: number, dpi = 110, file?: string) => `${paper(run, pid)}/page/${n}.png${q({ dpi, file })}`,
  dossierMdUrl: (run: string, pid: string) => `${paper(run, pid)}/dossier.md`,
  dossierHtmlUrl: (run: string, pid: string) => `${paper(run, pid)}/dossier.html`,
  exportUrl: (run: string) => `/api/runs/${e(run)}/export.zip`,
  eventsUrl: (run: string) => `/api/runs/${e(run)}/events`,
};
