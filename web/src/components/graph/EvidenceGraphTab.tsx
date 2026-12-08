import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ApiError, api } from "../../api/client";
import type { EvidenceEdge, EvidenceGraph } from "../../api/types";
import { useActiveLocator } from "../../state/ActiveLocator";
import { citationForNode, impactedClaims, layoutGraph, looksLikeLocator, nodeStatus, type NodeStatus, type NodeType } from "./graphLogic";
import "./graph.css";

const TYPE_LABEL: Record<NodeType, string> = {
  claim: "Claim", table: "Table", figure: "Figure", section: "Text", analysis: "Analysis", dataset: "Dataset", code_file: "Code", check: "Check",
};
const TYPE_ICON: Record<NodeType, string> = {
  claim: "\u275D", table: "\u25A6", figure: "\u25A3", section: "\u00B6", analysis: "\u2211", dataset: "\u26C1", code_file: "</>", check: "\u2713?",
};
const STATUS: Record<NodeStatus, { icon: string; text: string }> = {
  contradicted: { icon: "\u26A0", text: "contradicted" },
  qualified: { icon: "\u25D0", text: "qualified" },
  supported: { icon: "\u2713", text: "supported" },
  linked: { icon: "\u2192", text: "linked" },
  isolated: { icon: "\u25CB", text: "no edges" },
};
const REL: Record<EvidenceEdge["relation"], { dash: string; icon: string }> = {
  supported_by: { dash: "", icon: "\u2713" },
  contradicted_by: { dash: "8 4", icon: "\u2717" },
  qualified_by: { dash: "2 4", icon: "~" },
  depends_on: { dash: "12 4 2 4", icon: "\u2192" },
  computed_from: { dash: "4 2", icon: "\u0192" },
  verified_by: { dash: "1 3", icon: "\u2611" },
};

interface NData extends Record<string, unknown> {
  type: NodeType;
  label: string;
  nodeId: string;
  status: NodeStatus;
  impacted: boolean;
  selected: boolean;
  dim: boolean;
}
type FlowNode = Node<NData, "verity">;

function VerityNode({ data }: NodeProps<FlowNode>) {
  const st = STATUS[data.status];
  return (
    <div
      className={`gnode shape-${data.type}${data.impacted ? " impacted" : ""}${data.selected ? " selected" : ""}${data.dim ? " dim" : ""}`}
      aria-label={`${TYPE_LABEL[data.type]} ${data.label}, ${st.text}${data.impacted ? ", affected" : ""}`}
    >
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className="gtype">
        <span aria-hidden="true">{TYPE_ICON[data.type]}</span>
        {TYPE_LABEL[data.type]}
        <span className="gstatus" title={st.text}><span aria-hidden="true">{st.icon}</span> {st.text}</span>
      </div>
      <div className="glabel" title={data.label}>{data.label}</div>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
}
const nodeTypes = { verity: VerityNode };

export function EvidenceGraphTab({ runId, paperId }: { runId: string; paperId: string }) {
  const q = useQuery({ queryKey: ["graph", runId, paperId], queryFn: () => api.graph(runId, paperId), retry: false });
  if (q.isPending) return <p className="muted" role="status">Loading evidence graph...</p>;
  if (q.isError) {
    const status = q.error instanceof ApiError ? `HTTP ${q.error.status}` : "Request failed";
    return <p className="state error" role="alert"><strong>Evidence graph could not be loaded ({status}).</strong> {q.error.message}</p>;
  }
  return <GraphBody graph={q.data} />;
}

function GraphBody({ graph }: { graph: EvidenceGraph }) {
  const { setActive } = useActiveLocator();
  const [selected, setSelected] = useState<string | null>(null);
  const known = useMemo(() => new Set(graph.nodes.map((n) => n.node_id)), [graph]);
  const edges = useMemo(() => graph.edges.filter((e) => known.has(e.src) && known.has(e.dst)), [graph, known]);
  const g = useMemo(() => ({ nodes: graph.nodes, edges }), [graph.nodes, edges]);
  const pos = useMemo(() => new Map(layoutGraph(g).map((p) => [p.node_id, p])), [g]);
  const impacted = useMemo(() => (selected ? impactedClaims(g, selected) : new Set<string>()), [g, selected]);
  const claimLabel = useMemo(() => new Map(graph.nodes.map((n) => [n.node_id, n.label])), [graph.nodes]);

  const select = (id: string) => {
    setSelected(id);
    const node = graph.nodes.find((n) => n.node_id === id);
    const c = node ? citationForNode(g, node) : null;
    if (c) setActive(c, [c]);
  };

  const flowNodes: FlowNode[] = graph.nodes.map((n) => ({
    id: n.node_id,
    type: "verity",
    position: { x: pos.get(n.node_id)?.x ?? 0, y: pos.get(n.node_id)?.y ?? 0 },
    draggable: false,
    connectable: false,
    data: {
      type: n.node_type, label: n.label, nodeId: n.node_id, status: nodeStatus(g, n.node_id),
      impacted: impacted.has(n.node_id), selected: selected === n.node_id, dim: selected !== null && selected !== n.node_id && !impacted.has(n.node_id),
    },
  }));
  const flowEdges: Edge[] = edges.map((e) => ({
    id: e.edge_id,
    source: e.src,
    target: e.dst,
    label: `${REL[e.relation].icon} ${e.relation}`,
    markerEnd: { type: MarkerType.ArrowClosed },
    style: { strokeDasharray: REL[e.relation].dash || undefined, strokeWidth: 2, stroke: "var(--fg)" },
    labelStyle: { fontSize: 10, fontWeight: 600, fill: "var(--fg)" },
    labelBgStyle: { fill: "var(--surface)" },
    ariaLabel: `${claimLabel.get(e.src) ?? e.src} ${e.relation} ${claimLabel.get(e.dst) ?? e.dst}`,
  }));

  if (graph.nodes.length === 0 || edges.length === 0) {
    return (
      <div className="graph-tab">
        <p className="state" role="status">
          The evidence graph has no edges: no claim is linked to verified evidence for this paper, so there is nothing to draw.
          {graph.nodes.length ? ` ${graph.nodes.length} claim node(s) exist without links.` : ""}
        </p>
        {graph.nodes.length ? <NodeTable graph={graph} g={g} selected={selected} impacted={impacted} onSelect={select} /> : null}
      </div>
    );
  }

  return (
    <div className="graph-tab">
      <ul className="legend" aria-label="Legend">
        {(Object.keys(REL) as EvidenceEdge["relation"][]).map((r) => (
          <li key={r}>
            <svg width="40" height="8" aria-hidden="true"><line x1="0" y1="4" x2="40" y2="4" stroke="currentColor" strokeWidth="2" strokeDasharray={REL[r].dash || undefined} /></svg>{" "}
            {REL[r].icon} {r}
          </li>
        ))}
      </ul>
      <div className="flow" role="group" aria-label="Evidence graph diagram. A text list of the same nodes follows below.">
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          nodeTypes={nodeTypes}
          fitView
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable
          onNodeClick={(_, n) => select(n.id)}
          onPaneClick={() => setSelected(null)}
          proOptions={{ hideAttribution: true }}
        >
          <Background />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      <Impact graph={graph} selected={selected} impacted={impacted} />
      <NodeTable graph={graph} g={g} selected={selected} impacted={impacted} onSelect={select} />
    </div>
  );
}

function Impact({ graph, selected, impacted }: { graph: EvidenceGraph; selected: string | null; impacted: Set<string> }) {
  const label = (id: string) => graph.nodes.find((n) => n.node_id === id)?.label ?? id;
  return (
    <div aria-live="polite">
      {selected ? (
        <>
          <h3>Claims affected by {label(selected)}</h3>
          {impacted.size ? (
            <ul>{[...impacted].map((id) => <li key={id}><code>{id}</code> {label(id)}</li>)}</ul>
          ) : <p className="muted">No claim depends on this node.</p>}
        </>
      ) : <p className="muted">Select a node to highlight every claim downstream of it.</p>}
    </div>
  );
}

function NodeTable({ graph, g, selected, impacted, onSelect }: {
  graph: EvidenceGraph; g: { edges: EvidenceEdge[] }; selected: string | null; impacted: Set<string>; onSelect: (id: string) => void;
}) {
  return (
    <>
      <h3>Nodes and links (text equivalent)</h3>
      <table>
        <caption className="sr-only">Evidence graph nodes with their type, status and links</caption>
        <thead><tr><th scope="col">Type</th><th scope="col">Node</th><th scope="col">Status</th><th scope="col">Links</th><th scope="col">Action</th></tr></thead>
        <tbody>
          {graph.nodes.map((n) => {
            const out = g.edges.filter((e) => e.src === n.node_id);
            const inc = g.edges.filter((e) => e.dst === n.node_id);
            const st = STATUS[nodeStatus({ nodes: graph.nodes, edges: g.edges }, n.node_id)];
            return (
              <tr key={n.node_id} className={`${selected === n.node_id ? "selected" : ""} ${impacted.has(n.node_id) ? "impacted" : ""}`}>
                <td>{TYPE_ICON[n.node_type]} {TYPE_LABEL[n.node_type]}</td>
                <td>{n.label}<br /><code className="muted">{n.node_id}</code></td>
                <td>{st.icon} {st.text}{impacted.has(n.node_id) && selected !== n.node_id ? " (affected)" : ""}</td>
                <td>
                  {out.map((e) => <div key={e.edge_id}>{e.relation} &rarr; {e.dst}</div>)}
                  {inc.map((e) => <div key={e.edge_id}>{e.src} &rarr; {e.relation}</div>)}
                </td>
                <td>
                  <button type="button" onClick={() => onSelect(n.node_id)} aria-pressed={selected === n.node_id}>
                    {looksLikeLocator(n.node_id) ? "Select and show source" : "Select"}
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
