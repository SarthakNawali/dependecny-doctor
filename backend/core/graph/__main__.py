"""Print the dependency graph of a local repository as JSON."""

import argparse
from subprocess import CalledProcessError

import networkx as nx
from git.exc import GitError

from backend.core.graph import build_graph, serialize_graph
from backend.integrations.repository_loader import load_local_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", default=".")
    parser.add_argument("--revision", choices=["base", "index", "head"], default="head")
    parser.add_argument(
        "--focus",
        help="Show dependencies and dependents for a repository-relative file",
    )
    args = parser.parse_args()
    try:
        snapshot = load_local_snapshot(args.repository)
        graph = build_graph(getattr(snapshot, f"{args.revision}_files"))
        result = serialize_graph(
            graph, focus=args.focus, warnings=snapshot.metadata.warnings
        )
    except (ValueError, OSError, GitError, CalledProcessError, nx.NodeNotFound) as exc:
        parser.error(str(exc))
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
