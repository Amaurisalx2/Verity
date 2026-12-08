import { useParams } from "react-router-dom";
import { useInvestigation } from "@/hooks/useInvestigation";

export function WorkspacePage() {
  const { id } = useParams();
  const { state } = useInvestigation(id);
  return <div className="verity"><p>Workspace {state.id}</p></div>;
}
