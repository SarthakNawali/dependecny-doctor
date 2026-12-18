"""Manually invoked read-only CLI smoke test for GitHub repository snapshot generation.

Note:
    This trusted local CLI authenticates using the configured GitHub App installation ID
    (`GITHUB_INSTALLATION_ID`). Production FastAPI endpoints (`POST /github/snapshot` and
    `POST /github/analyze`) additionally enforce per-user GitHub OAuth session authorization.

Usage (from project root):
    .\\.venv\\Scripts\\python.exe scripts\\test_repository_snapshot.py --owner SarthakNawali --repo money --pr 1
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
from cloud.github.installation import InstallationService, normalize_repository
from cloud.github.models import RepositoryInfo
from cloud.github.pull_requests import PullRequestService
from cloud.github.repositories import RepositoryService
from cloud.github.repository_fetcher import RepositoryFetcher
from cloud.github.snapshot_validator import SnapshotValidator
from cloud.github.token_manager import InstallationTokenManager
from cloud.services.analysis_adapter import AnalysisAdapter, CoreEngineError
from cloud.utils.security import validate_github_identifier


class _CLIInstallationVerifier(InstallationService):
    """CLI-only verifier checking repository authorization via the installation token."""

    def __init__(
        self,
        *,
        api_client: GitHubAPIClient,
        app_auth: GitHubAppAuth,
        token_manager: InstallationTokenManager,
    ) -> None:
        super().__init__(api_client=api_client, app_auth=app_auth)
        self._token_manager = token_manager

    async def verify_repository_access(
        self,
        installation_id: int,
        owner: str,
        repo: str,
        *,
        user_token: str,
    ) -> RepositoryInfo:
        del user_token
        clean_owner = validate_github_identifier(owner, kind="owner")
        clean_repo = validate_github_identifier(repo, kind="repository")
        target = f"{clean_owner}/{clean_repo}".lower()

        inst_token = await self._token_manager.get_token(installation_id)
        page_result = await self._api_client.paginate(
            "/installation/repositories",
            token=inst_token,
            items_key="repositories",
            max_pages=20,
        )
        for item in page_result.items:
            if isinstance(item, dict):
                repo_info = normalize_repository(item)
                if repo_info.full_name.lower() == target:
                    return repo_info

        raise GitHubPermissionError(
            f"Repository '{clean_owner}/{clean_repo}' is not authorized for installation {installation_id}.",
            status_code=403,
        )


async def _run_snapshot_smoke_test(
    owner: str,
    repo: str,
    pr_number: int,
    *,
    run_analysis: bool,
) -> int:
    print("=" * 48)
    print("DEPENDENCY DOCTOR - REPOSITORY SNAPSHOT TEST")
    print("=" * 48)
    print()

    settings = get_settings()
    if not settings.GITHUB_INSTALLATION_ID:
        print("[FAIL] GITHUB_INSTALLATION_ID is not configured.")
        return 1

    installation_id = settings.GITHUB_INSTALLATION_ID
    print(f"[INFO] CLI mode: installation-only check (installation_id={installation_id})")
    print("[INFO] Production HTTP routes additionally require user OAuth authentication.")
    print()

    app_auth = GitHubAppAuth(settings=settings)
    async with GitHubAPIClient(settings=settings) as api_client:
        token_manager = InstallationTokenManager(app_auth=app_auth, api_client=api_client)
        installation_service = _CLIInstallationVerifier(
            api_client=api_client,
            app_auth=app_auth,
            token_manager=token_manager,
        )
        repository_service = RepositoryService(
            api_client=api_client,
            installation_service=installation_service,
            token_manager=token_manager,
        )
        pr_service = PullRequestService(api_client=api_client)
        validator = SnapshotValidator(settings=settings)
        fetcher = RepositoryFetcher(
            api_client=api_client,
            installation_service=installation_service,
            token_manager=token_manager,
            repository_service=repository_service,
            pull_request_service=pr_service,
            settings=settings,
            snapshot_validator=validator,
        )

        try:
            build = await fetcher.fetch_pr_snapshot_with_report(
                installation_id=installation_id,
                owner=owner,
                repository=repo,
                pull_request_number=pr_number,
                user_token="cli-installation-mode",
            )
        except (ConfigurationError, GitHubError, ValueError) as exc:
            print(f"[FAIL] {exc}")
            return 1

        snap = build.snapshot
        diag = build.diagnostics
        validation = validator.validate(
            snap,
            require_complete=True,
            references_stable=diag.references_stable,
        )

        print(f"Repository: {snap.repository}")
        print(f"PR Number: {snap.pull_request_number}")
        print(f"PR Title: {diag.pull_request_title}")
        print(f"Target Base SHA: {snap.target_base_ref}")
        print(f"Merge Base SHA: {snap.base_ref}")
        print(f"Head SHA: {snap.head_ref}")
        print()
        print(f"Base Tree Entries: {diag.base_tree_entry_count}")
        print(f"Head Tree Entries: {diag.head_tree_entry_count}")
        print(f"Base Snapshot Files: {snap.metadata.base_files_count}")
        print(f"Head Snapshot Files: {snap.metadata.head_files_count}")
        print(f"Changed Files (Supported Scope): {snap.metadata.changed_files_count}")
        print(f"Excluded Files: {diag.excluded_file_count}")
        print(f"Failed Files: {diag.failed_file_count}")
        print(f"Downloaded Bytes: {diag.downloaded_bytes}")
        print(f"Blob Reuse Count: {diag.blob_reuse_count}")
        print(f"Base Snapshot Complete: {diag.base_snapshot_complete}")
        print(f"Head Snapshot Complete: {diag.head_snapshot_complete}")
        print(f"References Stable: {diag.references_stable}")
        print(f"Duration (seconds): {diag.duration_seconds}")

        if snap.metadata.warnings:
            print()
            print("Warnings:")
            for warning in snap.metadata.warnings:
                print(f"  - {warning}")

        if validation.errors:
            print()
            print("Validation Errors:")
            for err in validation.errors:
                print(f"  - {err}")

        if run_analysis:
            print()
            if not snap.metadata.snapshot_complete:
                print("[SKIP] Core engine analysis skipped because snapshot is incomplete.")
            else:
                adapter = AnalysisAdapter(settings=settings, validator=validator)
                try:
                    analysis_out = adapter.analyze_in_process(snap, require_complete=True)
                    report = analysis_out.get("analysis", {})
                    print(
                        "[OK] Core Engine Analysis: "
                        f"risk={report.get('risk')}, blast_radius={report.get('blast_radius')}, "
                        f"direct={len(report.get('direct_files', []))}, "
                        f"indirect={len(report.get('indirect_files', []))}, "
                        f"complete={report.get('complete')}"
                    )
                except CoreEngineError as exc:
                    print(f"[FAIL] Core engine analysis error: {exc}")
                    return 2

        print()
        if validation.valid and snap.metadata.snapshot_complete:
            print("Overall Result: PASS - Repository snapshot generated and validated.")
            return 0

        print("Overall Result: FAIL - Snapshot is incomplete or failed validation.")
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only live CLI smoke test for GitHub repository snapshot generation."
    )
    parser.add_argument("--owner", required=True, help="GitHub repository owner.")
    parser.add_argument("--repo", required=True, help="GitHub repository name.")
    parser.add_argument("--pr", type=int, required=True, help="Pull request number.")
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="Also run Developer 1's core analysis engine in-process on the snapshot.",
    )
    args = parser.parse_args()

    if args.pr <= 0:
        parser.error("--pr must be a positive integer.")

    return asyncio.run(
        _run_snapshot_smoke_test(args.owner, args.repo, args.pr, run_analysis=args.analyze)
    )


if __name__ == "__main__":
    raise SystemExit(main())
