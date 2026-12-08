import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import { Badge } from "./Badge";
import { formatDate, runStatusBadge } from "./labels";

export function RunList() {
  const q = useQuery({ queryKey: ["runs"], queryFn: api.runs, refetchInterval: 5000 });
  return (
    <section aria-labelledby="runs-heading">
      <h2 id="runs-heading">Previous runs</h2>
      {q.isPending ? <p role="status">Loading runs…</p> : null}
      {q.isError ? <p className="error-banner" role="alert">Could not load runs: {q.error.message}</p> : null}
      {q.data && q.data.length === 0 ? <p>No runs yet. Start one above.</p> : null}
      {q.data && q.data.length > 0 ? (
        <table>
          <thead><tr><th scope="col">Run</th><th scope="col">Created</th><th scope="col">Status</th><th scope="col">Papers</th></tr></thead>
          <tbody>
            {q.data.map((r) => (
              <tr key={r.run_id}>
                <th scope="row"><Link to={`/run/${encodeURIComponent(r.run_id)}`}>{r.run_id}</Link></th>
                <td>{formatDate(r.created_at)}</td>
                <td><Badge spec={runStatusBadge(r.status)}>{r.status}</Badge></td>
                <td>{r.papers}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
