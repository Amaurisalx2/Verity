import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { HealthPanel } from "../components/runs/HealthPanel";
import { RunList } from "../components/runs/RunList";
import { StartRunForm } from "../components/runs/StartRunForm";

export function RunsPage() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  return (
    <>
      <h1>Runs</h1>
      <div className="runs-grid">
        <StartRunForm health={health.data} />
        <HealthPanel />
      </div>
      <RunList />
    </>
  );
}
