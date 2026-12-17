"""Manually invoked read-only verification script for GitHub pull request retrieval and validation.

Usage (from project root):
    .\\.venv\\Scripts\\python.exe scripts\\test_pull_requests.py --owner SarthakNawali --repo money
    .\\.venv\\Scripts\\python.exe scripts\\test_pull_requests.py --owner SarthakNawali --repo money --pr 1
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from cloud.config import ConfigurationError, get_settings
from cloud.github.exceptions import GitHubError, GitHubPermissionError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.installation import normalize_repository
from cloud.github.pull_requests import PullRequestService
from cloud.github.token_manager import InstallationTokenManager


def _print_header() -> None:
    print("=" * 40)
    print("DEPENDENCY DOCTOR - PR INTEGRATION TEST")
    print("=" * 40)
    print()


async def _verify_installation_repo(
    *,
    api_client: GitHubAPIClient,
    inst_token: str,
    owner: str,
    repo: str,
) -> str:
    page_result = await api_client.paginate(
        "/installation/repositories",
        token=inst_token,
        items_key="repositories",
        max_pages=20,
    )
    target = f"{owner}/{repo}".lower()
    for item in page_result.items:
        if isinstance(item, dict):
            normalized = normalize_repository(item)
            if normalized.full_name.lower() == target:
                return normalized.full_name
    raise GitHubPermissionError(
        f"Repository '{owner}/{repo}' is not authorized for the configured GitHub App installation."
    )


async def _run_pr_test(owner: str, repo: str, pr_number: int | None, state: str) -> int:
    _print_header()
    settings = get_settings()
    if not settings.GITHUB_INSTALLATION_ID:
        print("[FAIL] GITHUB_INSTALLATION_ID is not configured.")
        return 1

    installation_id = settings.GITHUB_INSTALLATION_ID
    app_auth = GitHubAppAuth(settings=settings)

    async with GitHubAPIClient(settings=settings) as api_client:
        token_manager = InstallationTokenManager(app_auth=app_auth, api_client=api_client)
        pr_service = PullRequestService(api_client=api_client)

        try:
            app_auth.generate_jwt()
            print("[SUCCESS] GitHub authentication")

            inst_token = await token_manager.get_token(installation_id)
            print("[SUCCESS] Installation access")

            repo_full_name = await _verify_installation_repo(
                api_client=api_client,
                inst_token=inst_token,
                owner=owner,
                repo=repo,
            )
            print("[SUCCESS] Repository access")
            print()
            print(f"Repository: {repo_full_name}")
            print()

            pulls, list_warnings = await pr_service.list_pull_requests(
                owner,
                repo,
                token=inst_token,
                state=state,
            )
            if pulls:
                summary_list = ", ".join(f"#{p.number} ({p.state}: {p.title})" for p in pulls[:10])
                print(f"{state.capitalize()} pull requests ({len(pulls)}): {summary_list}")
            else:
                print(f"{state.capitalize()} pull requests: none (0 found)")

            for warn in list_warnings:
                print(f"[WARNING] {warn}")

            if pr_number is None:
                if not pulls:
                    print()
                    print(
                        "Next Action: Open a pull request on GitHub (for example from "
                        "'test/dependency-doctor' into the default branch), or re-run with "
                        "--state all / --pr <NUMBER>."
                    )
                else:
                    first_pr = pulls[0].number
                    print()
                    print(
                        f"Next Action: Inspect a pull request with --pr {first_pr} to validate "
                        "changed files, commits, and merge-base references."
                    )
                return 0

            print()
            pr = await pr_service.get_pull_request(
                owner,
                repo,
                pr_number,
                token=inst_token,
                resolve_merge_base=True,
            )
            files_res = await pr_service.get_changed_files(
                owner,
                repo,
                pr_number,
                token=inst_token,
                expected_changed_files=pr.changed_files_count,
            )
            validation = await pr_service.validate_pull_request(
                owner,
                repo,
                pr_number,
                token=inst_token,
            )

            total_additions = (
                pr.additions
                if pr.additions is not None
                else sum(f.additions for f in files_res.files)
            )
            total_deletions = (
                pr.deletions
                if pr.deletions is not None
                else sum(f.deletions for f in files_res.files)
            )
            commits_display = (
                pr.commits_count if pr.commits_count is not None else "unknown"
            )

            print(f"PR Number: {pr.number}")
            print(f"PR Title: {pr.title}")
            print(f"PR State: {pr.state} (draft={pr.draft}, merged={pr.merged})")
            print(f"Base Branch: {pr.base_ref}")
            print(f"Head Branch: {pr.head_ref}")
            print(f"Target Base SHA: {pr.base_sha}")
            print(f"Merge Base SHA: {pr.merge_base_sha or 'UNRESOLVED'}")
            print(f"Head SHA: {pr.head_sha}")
            print()
            print(f"Changed Files: {len(files_res.files)}")
            print(f"Additions: {total_additions}")
            print(f"Deletions: {total_deletions}")
            print(f"Commits: {commits_display}")
            print()
            print("--- CHANGED FILES ---")
            print()
            if not files_res.files:
                print("(no changed files reported)")
            for changed in files_res.files:
                print(f"Filename: {changed.path}")
                if changed.previous_path:
                    print(f"Previous Filename: {changed.previous_path}")
                print(f"Status: {changed.status}")
                print(f"Patch Available: {changed.patch_available}")
                print()

            print("--- VALIDATION ---")
            print()
            print(f"Changed Files Complete: {validation.changed_files_complete}")
            print(f"Commits Complete: {validation.commits_complete}")
            print(f"References Stable: {validation.references_stable}")
            print(f"Merge Base Resolved: {validation.merge_base_resolved}")
            if validation.warnings:
                for warn in validation.warnings:
                    print(f"Warning: {warn}")
            if validation.errors:
                for err in validation.errors:
                    print(f"Error: {err}")
            print()

            if validation.valid and validation.merge_base_resolved:
                print("Final Result: PASS - Pull request retrieved and validated successfully.")
                return 0

            if validation.valid and not validation.merge_base_resolved:
                print(
                    "Final Result: PARTIAL - Retrieval succeeded, but merge-base could not be resolved."
                )
                return 2

            print("Final Result: FAIL - Pull request validation detected incomplete or unstable data.")
            return 2

        except (ConfigurationError, GitHubError, ValueError) as exc:
            print(f"[FAIL] {exc}")
            return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only live verification script for GitHub pull request retrieval."
    )
    parser.add_argument("--owner", required=True, help="GitHub repository owner.")
    parser.add_argument("--repo", required=True, help="GitHub repository name.")
    parser.add_argument("--pr", type=int, default=None, help="Optional pull request number to inspect.")
    parser.add_argument(
        "--state",
        choices=("open", "closed", "all"),
        default="open",
        help="Pull request state filter when listing (default: open).",
    )
    args = parser.parse_args()

    if args.pr is not None and args.pr <= 0:
        parser.error("--pr must be a positive integer.")

    return asyncio.run(_run_pr_test(args.owner, args.repo, args.pr, args.state))


if __name__ == "__main__":
    raise SystemExit(main())
