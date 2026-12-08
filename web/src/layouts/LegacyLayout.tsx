import { Link, Outlet } from "react-router-dom";
import { ViewModeProvider } from "@/state/ViewMode";

/** The audit screens built before the command center: light, plain CSS. */
export function LegacyLayout() {
  return (
    <ViewModeProvider>
      <header className="topbar">
        <Link to="/" className="brand">Verity</Link>
        <Link to="/runs">All investigations</Link>
        <span className="muted">Automated review. Findings are discrepancies in the reported material, not determinations about the authors.</span>
      </header>
      <main>
        <Outlet />
      </main>
    </ViewModeProvider>
  );
}
