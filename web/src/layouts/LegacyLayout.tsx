import { Link, Outlet } from "react-router-dom";
import { ViewModeProvider } from "@/state/ViewMode";
import "@/styles/audit-dark.css";

/** The audit screens (investigation, dossier, collection) in the command center's dark theme (styles/audit-dark.css). */
export function LegacyLayout() {
  return (
    <ViewModeProvider>
      <div className="audit-dark">
      <header className="topbar">
        <Link to="/" className="brand">Verity</Link>
        <Link to="/runs">All investigations</Link>
        <span className="muted">Automated review. Findings are discrepancies in the reported material, not determinations about the authors.</span>
      </header>
      <main>
        <Outlet />
      </main>
      </div>
    </ViewModeProvider>
  );
}
