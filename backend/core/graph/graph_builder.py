"""Construct one directed file graph per snapshot revision."""

from collections.abc import Iterable, Mapping

import networkx as nx

from backend.core.parser import parse_files
from backend.models.dependency import ParsedFile


def build_graph(files: Mapping[str, str]) -> nx.DiGraph:
    """Include every snapshot file, even isolated files and JSON assets."""
    return build_parsed_graph(parse_files(files), paths=files)


def build_parsed_graph(
    parsed: Mapping[str, ParsedFile], *, paths: Iterable[str] = ()
) -> nx.DiGraph:
    """Reuse Phase 2 output. Each edge preserves all supporting import sites."""
    graph = nx.DiGraph()
    graph.add_nodes_from(paths)
    for path, facts in parsed.items():
        if path != facts.path:
            raise ValueError(f"Parser path {facts.path!r} does not match {path!r}")
        other_imports = []
        graph.add_node(path, diagnostics=facts.diagnostics, other_imports=other_imports)
        for item in facts.imports:
            if item.resolution != "resolved":
                other_imports.append(item)
                continue
            target = item.resolved_path
            if not target:
                raise ValueError(f"Resolved import in {path}:{item.line} has no path")
            if not graph.has_edge(path, target):
                graph.add_edge(path, target, imports=[])
            graph[path][target]["imports"].append(item)
    return graph
