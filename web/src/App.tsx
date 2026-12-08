import { Link, Route, Routes } from "react-router-dom";
import { LegacyLayout } from "./layouts/LegacyLayout";
import { LandingPage } from "./pages/LandingPage";
import { WorkspacePage } from "./pages/WorkspacePage";
import { InvestigationsPage } from "./pages/InvestigationsPage";
import { RunPage } from "./pages/RunPage";
import { PaperPage } from "./pages/PaperPage";
import { CollectionPage } from "./pages/CollectionPage";

export function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/i/:id" element={<WorkspacePage />} />
      <Route path="/runs" element={<InvestigationsPage />} />
      <Route element={<LegacyLayout />}>
        <Route path="/run/:id" element={<RunPage />} />
        <Route path="/run/:id/paper/:pid" element={<PaperPage />} />
        <Route path="/run/:id/collection" element={<CollectionPage />} />
        <Route path="*" element={<p>Page not found. <Link to="/runs">Back to investigations</Link></p>} />
      </Route>
    </Routes>
  );
}
