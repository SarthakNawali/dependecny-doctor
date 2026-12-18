"""Report the impact of local changes from HEAD to the working tree."""

import argparse
from subprocess import CalledProcessError

from git.exc import GitError

from backend.core.pipeline import analyze_snapshot
from backend.integrations.repository_loader import load_local_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", default=".")
    args = parser.parse_args()
    try:
        report = analyze_snapshot(load_local_snapshot(args.repository))
    except (ValueError, OSError, GitError, CalledProcessError) as exc:
        parser.error(str(exc))
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
