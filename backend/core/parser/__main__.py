"""Print syntax facts and diagnostics for a local repository revision."""

import argparse
import json
from subprocess import CalledProcessError

from git.exc import GitError

from backend.core.parser import parse_files
from backend.integrations.repository_loader import load_local_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", default=".")
    parser.add_argument("--revision", choices=["base", "index", "head"], default="head")
    args = parser.parse_args()
    try:
        snapshot = load_local_snapshot(args.repository)
    except (ValueError, OSError, GitError, CalledProcessError) as exc:
        parser.error(str(exc))
    files = parse_files(getattr(snapshot, f"{args.revision}_files"))
    print(
        json.dumps(
            {
                "revision": args.revision,
                "metadata": snapshot.metadata.model_dump(),
                "files": {path: file.model_dump() for path, file in files.items()},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
