import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import "./runs.css";

export function HealthPanel() {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health });
  return (
    <section className="card" aria-labelledby="health-heading">
      <h2 id="health-heading">What will run</h2>
      {q.isPending ? <p role="status">Loading server configuration…</p> : null}
      {q.isError ? <p className="error-banner" role="alert">Could not read the server configuration: {q.error.message}</p> : null}
      {q.data ? (
        <>
          <h3>Models</h3>
          <dl className="kv">
            {Object.entries(q.data.models).map(([role, model]) => (<div key={role} style={{ display: "contents" }}><dt>{role}</dt><dd>{model}</dd></div>))}
          </dl>
          <h3>API keys</h3>
          <dl className="kv">
            {Object.entries(q.data.keys_present).map(([name, ok]) => (
              <div key={name} style={{ display: "contents" }}><dt>{name}</dt><dd>{ok ? "✔ present" : "✖ missing"}</dd></div>
            ))}
          </dl>
          <h3>Code sandbox</h3>
          <p>{q.data.sandbox_usable ? "✔ Usable" : "✖ Not usable"}: {q.data.sandbox_reason}</p>
          <p className="muted">Runs are stored in {q.data.runs_dir}</p>
        </>
      ) : null}
    </section>
  );
}
