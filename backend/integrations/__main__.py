"""Print a local snapshot as JSON."""

import argparse
from subprocess import CalledProcessError

from git.exc import GitError

from backend.integrations.repository_loader import load_local_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", default=".")
    args = parser.parse_args()
    try:
        snapshot = load_local_snapshot(args.repository)
    except (ValueError, OSError, GitError, CalledProcessError) as exc:
        parser.error(str(exc))
    print(snapshot.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
