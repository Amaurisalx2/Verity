"""Evidence graph file format (plan 5.5). Traversal lives in verify/graph.py (M6)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .claim import EvidenceEdge

NodeType = Literal["claim", "table", "figure", "section", "analysis", "dataset", "code_file", "check"]


class GraphNode(BaseModel):
    node_id: str
    node_type: NodeType
    label: str


class EvidenceGraph(BaseModel):
    paper_id: str
    nodes: list[GraphNode] = []
    edges: list[EvidenceEdge] = []
