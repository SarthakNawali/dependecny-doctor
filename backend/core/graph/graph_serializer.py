"""Deterministic output for the extension and API."""

from collections.abc import Iterable

import networkx as nx

from backend.core.graph.graph_traversal import circular_groups, neighborhood
from backend.models.graph import DependencyEdge, DependencyGraph, FileNode


def serialize_graph(
    graph: nx.DiGraph, *, focus: str | None = None, warnings: Iterable[str] = ()
) -> DependencyGraph:
    """Only compute transitive results for a requested file to bound output size."""
    return DependencyGraph(
        nodes=[
            FileNode(
                id=path,
                diagnostics=data.get("diagnostics", []),
                other_imports=data.get("other_imports", []),
            )
            for path, data in sorted(graph.nodes(data=True))
        ],
        edges=[
            DependencyEdge(source=source, target=target, imports=data["imports"])
            for source, target, data in sorted(graph.edges(data=True))
        ],
        circular_groups=circular_groups(graph),
        focus=neighborhood(graph, focus) if focus is not None else None,
        warnings=list(warnings),
    )
