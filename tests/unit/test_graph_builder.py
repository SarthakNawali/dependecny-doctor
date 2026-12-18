import json
from pathlib import Path

import networkx as nx
import pytest

from backend.core.graph import (
    build_graph,
    build_parsed_graph,
    circular_groups,
    dependencies,
    dependents,
    serialize_graph,
)
from backend.core.parser import parse_files
from backend.models.graph import DependencyGraph, Reachability

ROOT = Path(__file__).resolve().parents[2]


def test_demo_edges_and_reverse_queries():
    root = ROOT / "demo-repository"
    files = {
        p.relative_to(root).as_posix(): p.read_text()
        for p in (root / "src").glob("*.ts")
    }
    graph = build_graph(files)
    assert isinstance(graph, nx.DiGraph)
    assert set(graph) == set(files)
    assert set(graph.edges) == {
        ("src/checkout.ts", "src/auth.ts"),
        ("src/checkout.ts", "src/email.ts"),
        ("src/checkout.ts", "src/orders.ts"),
        ("src/dashboard.ts", "src/orders.ts"),
        ("src/dashboard.ts", "src/profile.ts"),
        ("src/profile.ts", "src/auth.ts"),
    }
    assert dependencies(graph, "src/dashboard.ts") == Reachability(
        direct=["src/orders.ts", "src/profile.ts"], indirect=["src/auth.ts"]
    )
    assert dependents(graph, "src/auth.ts") == Reachability(
        direct=["src/checkout.ts", "src/profile.ts"], indirect=["src/dashboard.ts"]
    )
    assert not circular_groups(graph)


def test_shortest_path_wins_and_diamond_is_deduplicated():
    graph = build_graph(
        {
            "a.ts": "import './b'; import './c'; import './d';",
            "b.ts": "import './d'; import './e';",
            "c.ts": "import './e';",
            "d.ts": "",
            "e.ts": "",
        }
    )
    assert dependencies(graph, "a.ts") == Reachability(
        direct=["b.ts", "c.ts", "d.ts"], indirect=["e.ts"]
    )
    assert dependents(graph, "d.ts") == Reachability(
        direct=["a.ts", "b.ts"], indirect=[]
    )


def test_overlapping_cycles_self_import_and_outgoing_edge():
    graph = build_graph(
        {
            "a.ts": "import './b';",
            "b.ts": "import './a'; import './c';",
            "c.ts": "import './b'; import './d';",
            "d.ts": "import './d';",
            "lone.ts": "",
        }
    )
    assert circular_groups(graph) == [["a.ts", "b.ts", "c.ts"], ["d.ts"]]
    assert dependencies(graph, "a.ts") == Reachability(
        direct=["b.ts"], indirect=["c.ts", "d.ts"]
    )
    assert dependencies(graph, "d.ts") == Reachability(direct=[], indirect=[])
    assert dependents(graph, "d.ts") == Reachability(
        direct=["c.ts"], indirect=["a.ts", "b.ts"]
    )
    assert ("d.ts", "d.ts") in graph.edges


def test_multiple_sites_on_one_edge_and_json_target():
    files = {
        "file.ts": """import type {User} from './api';
export {get} from './api.js';
const lib = require('./api');
import('./api');
import './data.json';""",
        "api.ts": "",
        "data.json": "{}",
        "isolated.json": "{}",
    }
    graph = build_parsed_graph(parse_files(files), paths=files)
    assert len(graph.edges) == 2
    sites = graph["file.ts"]["api.ts"]["imports"]
    assert [(s.kind, s.line) for s in sites] == [
        ("import", 1),
        ("reexport", 2),
        ("require", 3),
        ("dynamic", 4),
    ]
    assert sites[0].bindings[0].type_only
    assert set(nx.isolates(graph)) == {"isolated.json"}
    assert set(graph) == set(files)


def test_incomplete_input_preserves_diagnostics_without_phantom_nodes():
    files = {"bad.ts": "import './missing'; import 'pkg'; import(name); const x = ;"}
    result = serialize_graph(build_graph(files), warnings=["Skipped another file"])
    assert len(result.nodes) == 1 and not result.edges
    assert result.warnings == ["Skipped another file"]
    node = result.nodes[0]
    assert [item.resolution for item in node.other_imports] == [
        "unresolved",
        "external",
        "dynamic",
    ]
    assert {d.code for d in node.diagnostics} == {
        "unresolved_import",
        "dynamic_import",
        "syntax_error",
    }


def test_stable_serialization_and_contract():
    files = {"z.ts": "import './a';", "a.ts": "import './z';"}
    payload = serialize_graph(build_graph(files), focus="z.ts").model_dump_json()
    reverse = dict(reversed(list(files.items())))
    assert (
        serialize_graph(build_graph(reverse), focus="z.ts").model_dump_json() == payload
    )
    result = DependencyGraph.model_validate_json(payload)
    assert result.circular_groups == [["a.ts", "z.ts"]]
    assert result.focus.dependencies.direct == ["a.ts"]
    assert result.focus.dependents.direct == ["a.ts"]
    schema = json.loads((ROOT / "shared/schemas/dependency-graph.json").read_text())
    assert schema == DependencyGraph.model_json_schema(mode="serialization")
    example = DependencyGraph.model_validate_json(
        (ROOT / "shared/examples/dependency-graph.json").read_text()
    )
    assert example.focus.dependencies.indirect == ["src/auth.ts"]


def test_empty_graph_and_missing_focus():
    graph = build_graph({})
    result = serialize_graph(graph)
    assert result.nodes == result.edges == result.circular_groups == []
    assert result.focus is None
    with pytest.raises(nx.NodeNotFound):
        serialize_graph(graph, focus="missing.ts")


def test_deep_cycle_does_not_use_python_recursion():
    graph = nx.DiGraph()
    nx.add_cycle(graph, [str(i) for i in range(2000)])
    assert len(circular_groups(graph)[0]) == 2000
    assert len(dependencies(graph, "0").indirect) == 1998
