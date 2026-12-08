import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { Health } from "../../api/types";
import { parsePaperList } from "./labels";
import "./runs.css";

type Mode = "folder" | "upload";

export function StartRunForm({ health }: { health: Health | undefined }) {
  const [mode, setMode] = useState<Mode>("folder");
  const [path, setPath] = useState("");
  const [papers, setPapers] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [noCode, setNoCode] = useState(false);
  const [noLlm, setNoLlm] = useState(false);
  const [cheap, setCheap] = useState(false);
  const nav = useNavigate();
  const qc = useQueryClient();

  const start = useMutation({
    mutationFn: () =>
      mode === "folder"
        ? api.startRun({ input_path: path.trim(), no_code: noCode, no_llm: noLlm, cheap, papers: parsePaperList(papers).length ? parsePaperList(papers) : null })
        : api.uploadRun(file as File, { no_code: noCode, no_llm: noLlm, cheap, papers: parsePaperList(papers).join(",") }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["runs"] });
      nav(`/run/${encodeURIComponent(r.run_id)}`);
    },
  });

  const ready = mode === "folder" ? path.trim() !== "" : file !== null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready && !start.isPending) start.mutate();
  };
  const anyKey = health ? Object.values(health.keys_present).some(Boolean) : true;

  return (
    <form className="card" onSubmit={submit} aria-labelledby="start-heading">
      <h2 id="start-heading">Start a run</h2>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="sr-only">Input source</legend>
        <div className="form-row inline">
          <label><input type="radio" name="mode" checked={mode === "folder"} onChange={() => setMode("folder")} /> Folder on the server</label>
          <label><input type="radio" name="mode" checked={mode === "upload"} onChange={() => setMode("upload")} /> Upload an archive</label>
        </div>
      </fieldset>
      {mode === "folder" ? (
        <div className="form-row">
          <label htmlFor="input-path">Folder path on the server (one sub-folder per paper)</label>
          <input id="input-path" type="text" value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\data\papers" autoComplete="off" />
        </div>
      ) : (
        <div className="form-row">
          <label htmlFor="archive">Archive (zip or tar) holding one folder per paper</label>
          <input id="archive" type="file" accept=".zip,.tar,.tgz,.tar.gz" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </div>
      )}
      <div className="form-row">
        <label htmlFor="papers">Only these papers (optional; ids separated by commas)</label>
        <input id="papers" type="text" value={papers} onChange={(e) => setPapers(e.target.value)} placeholder="P01, P02" autoComplete="off" />
      </div>
      <div className="form-row inline">
        <label><input type="checkbox" checked={noCode} onChange={(e) => setNoCode(e.target.checked)} /> No code execution</label>
        <label><input type="checkbox" checked={noLlm} onChange={(e) => setNoLlm(e.target.checked)} /> No LLM (deterministic checks only)</label>
        <label><input type="checkbox" checked={cheap} onChange={(e) => setCheap(e.target.checked)} /> Cheap models</label>
      </div>
      {health && !anyKey && !noLlm ? (
        <p className="notice" role="note">No API key is configured on the server, so LLM stages cannot run. Tick &ldquo;No LLM&rdquo; for a deterministic run.</p>
      ) : null}
      {health && !health.sandbox_usable && !noCode ? (
        <p className="notice" role="note">The code sandbox is not usable ({health.sandbox_reason}); supplied code will not be run.</p>
      ) : null}
      <button type="submit" className="primary" disabled={!ready || start.isPending}>{start.isPending ? "Starting…" : "Start run"}</button>
      {start.isError ? <p className="error-banner" role="alert">Could not start the run: {start.error instanceof Error ? start.error.message : String(start.error)}</p> : null}
    </form>
  );
}
