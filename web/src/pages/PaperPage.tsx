import { useCallback, useMemo, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { ActiveLocatorProvider } from "../state/ActiveLocator";
import { ChecksTab } from "../components/paper/ChecksTab";
import { DossierTab } from "../components/paper/DossierTab";
import { FindingsTab } from "../components/paper/FindingsTab";
import { PaperHeader } from "../components/paper/PaperHeader";
import { TabList, TabPanel, type TabDef } from "../components/paper/Tabs";
import { parsePaperUrl, type TabId } from "../components/paper/logic";
import { Async } from "../components/paper/ui";
import { EvidenceExplorer } from "../components/explorer/EvidenceExplorer";
import { EvidenceGraphTab } from "../components/graph/EvidenceGraphTab";

const TAB_DEFS: readonly TabDef<TabId>[] = [
  { id: "dossier", label: "Dossier" },
  { id: "findings", label: "Findings" },
  { id: "graph", label: "Evidence graph" },
  { id: "checks", label: "Checks" },
];

function PaperScreen({ runId, paperId }: { runId: string; paperId: string }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const url = parsePaperUrl(loc.search, loc.hash);
  const visited = useRef(new Set<TabId>());
  visited.current.add(url.tab);

  const dossierQ = useQuery({ queryKey: ["dossier", runId, paperId], queryFn: () => api.dossier(runId, paperId) });
  const papersQ = useQuery({ queryKey: ["papers", runId], queryFn: () => api.papers(runId) });
  const row = papersQ.data?.find((p) => p.paper_id === paperId);

  const hrefFor = useCallback(
    (tab: TabId, finding?: string) => {
      const sp = new URLSearchParams(loc.search);
      sp.set("tab", tab);
      if (finding) sp.set("finding", finding);
      else sp.delete("finding");
      return `${loc.pathname}?${sp.toString()}`;
    },
    [loc.pathname, loc.search],
  );
  const findingHref = useCallback((id: string) => hrefFor("findings", id), [hrefFor]);
  const selectTab = (t: TabId) => navigate(hrefFor(t), { replace: true });

  const claims = dossierQ.data?.claims ?? [];
  const idPrefix = "paper";
  const mounted = (t: TabId) => t === url.tab || visited.current.has(t);

  return (
    <div className="audit-layout">
      <div className="audit-left">
        {papersQ.isError ? <p role="alert" className="muted">Paper title unavailable: could not load the paper list.</p> : null}
        <Async q={dossierQ} what={`dossier for ${paperId}`}>
          {(d) => (
            <>
              <PaperHeader runId={runId} paperId={paperId} row={row} dossier={d} findingHref={findingHref} />
              <TabList tabs={TAB_DEFS} selected={url.tab} onSelect={selectTab} idPrefix={idPrefix} />
              <TabPanel id="dossier" idPrefix={idPrefix} selected={url.tab === "dossier"}>
                {mounted("dossier") ? <DossierTab runId={runId} paperId={paperId} dossier={d} findingHref={findingHref} /> : null}
              </TabPanel>
              <TabPanel id="findings" idPrefix={idPrefix} selected={url.tab === "findings"}>
                {mounted("findings") ? <FindingsTab runId={runId} paperId={paperId} claims={claims} focusId={url.findingId} focusKey={loc.key} /> : null}
              </TabPanel>
              <TabPanel id="graph" idPrefix={idPrefix} selected={url.tab === "graph"}>
                {url.tab === "graph" ? <EvidenceGraphTab runId={runId} paperId={paperId} /> : null}
              </TabPanel>
              <TabPanel id="checks" idPrefix={idPrefix} selected={url.tab === "checks"}>
                {mounted("checks") ? <ChecksTab runId={runId} paperId={paperId} /> : null}
              </TabPanel>
            </>
          )}
        </Async>
      </div>
      <aside className="explorer-pane" aria-label="Evidence Explorer">
        <EvidenceExplorer runId={runId} paperId={paperId} />
      </aside>
    </div>
  );
}

export function PaperPage() {
  const { id, pid } = useParams();
  const { search } = useLocation();
  const locator = useMemo(() => parsePaperUrl(search, "").locator, []); // eslint-disable-line react-hooks/exhaustive-deps -- initial locator only
  if (!id || !pid) return <p role="alert">Missing run or paper id in the address.</p>;
  return (
    <ActiveLocatorProvider key={`${id}/${pid}`} initial={locator ? { locator } : null}>
      <PaperScreen runId={id} paperId={pid} />
    </ActiveLocatorProvider>
  );
}
