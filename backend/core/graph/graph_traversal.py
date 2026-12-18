"""Cycle-safe file queries using shortest directed distance."""

import networkx as nx

from backend.models.graph import FileNeighborhood, Reachability


def dependencies(graph: nx.DiGraph, path: str) -> Reachability:
    """The starting file is excluded, even when it imports itself."""
    distances = nx.single_source_shortest_path_length(graph, path)
    return Reachability(
        direct=sorted(node for node, depth in distances.items() if depth == 1),
        indirect=sorted(node for node, depth in distances.items() if depth > 1),
    )


def dependents(graph: nx.DiGraph, path: str) -> Reachability:
    """Find consumers without copying or modifying the graph."""
    return dependencies(graph.reverse(copy=False), path)


def neighborhood(graph: nx.DiGraph, path: str) -> FileNeighborhood:
    return FileNeighborhood(
        path=path,
        dependencies=dependencies(graph, path),
        dependents=dependents(graph, path),
    )


def circular_groups(graph: nx.DiGraph) -> list[list[str]]:
    """Group mutually reachable files without enumerating every simple cycle."""
    self_imports = set(nx.nodes_with_selfloops(graph))
    return sorted(
        sorted(group)
        for group in nx.strongly_connected_components(graph)
        if len(group) > 1 or not group.isdisjoint(self_imports)
    )
