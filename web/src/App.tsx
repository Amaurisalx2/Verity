import { Link, Route, Routes } from "react-router-dom";
import { RunsPage } from "./pages/RunsPage";
import { RunPage } from "./pages/RunPage";
import { PaperPage } from "./pages/PaperPage";
import { CollectionPage } from "./pages/CollectionPage";
import { ViewModeProvider } from "./state/ViewMode";

export function App() {
  return (
    <ViewModeProvider>
      <header className="topbar">
        <Link to="/" className="brand">Scientific Evidence Intelligence</Link>
        <span className="muted">Automated review. Findings are discrepancies in the reported material, not determinations about the authors.</span>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<RunsPage />} />
          <Route path="/run/:id" element={<RunPage />} />
          <Route path="/run/:id/paper/:pid" element={<PaperPage />} />
          <Route path="/run/:id/collection" element={<CollectionPage />} />
          <Route path="*" element={<p>Page not found. <Link to="/">Back to runs</Link></p>} />
        </Routes>
      </main>
    </ViewModeProvider>
  );
}
