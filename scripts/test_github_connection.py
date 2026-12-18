"""Manually invoked read-only smoke test for GitHub App credentials and installation access.

Usage (from project root):
    python scripts/test_github_connection.py
    python scripts/test_github_connection.py --owner <owner> --repo <repo>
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
from cloud.github.exceptions import GitHubError
from cloud.github.github_api import GitHubAPIClient
from cloud.github.github_auth import GitHubAppAuth
from cloud.github.token_manager import InstallationTokenManager


async def _run_smoke_test(owner: str | None, repo: str | None) -> int:
    settings = get_settings()
    if not settings.GITHUB_INSTALLATION_ID:
        print("[FAIL] GITHUB_INSTALLATION_ID is not configured.")
        return 1

    installation_id = settings.GITHUB_INSTALLATION_ID
    print(f"[INFO] Checking GitHub App connection for installation_id={installation_id}")

    app_auth = GitHubAppAuth(settings=settings)
    async with GitHubAPIClient(settings=settings) as api_client:
        token_manager = InstallationTokenManager(app_auth=app_auth, api_client=api_client)

        try:
            jwt_token = app_auth.generate_jwt()
            print(f"[OK] Generated GitHub App JWT (length={len(jwt_token)} chars, value redacted).")

            inst_token = await token_manager.get_token(installation_id)
            print(
                f"[OK] Acquired installation access token (length={len(inst_token)} chars, value redacted)."
            )

            repos_page = await api_client.paginate(
                "/installation/repositories",
                token=inst_token,
                items_key="repositories",
                max_pages=5,
            )
            repo_names = [
                str(r["full_name"])
                for r in repos_page.items
                if isinstance(r, dict) and r.get("full_name")
            ]
            print(
                f"[OK] Retrieved {len(repo_names)} authorized repository(ies)"
                f"{' (truncated)' if repos_page.truncated else ''}: {', '.join(repo_names[:10])}"
            )

            if owner and repo:
                pulls = await api_client.get(
                    f"/repos/{owner}/{repo}/pulls",
                    token=inst_token,
                    params={"state": "all", "per_page": 10},
                )
                pr_numbers = [f"#{p.get('number')} ({p.get('state')})" for p in pulls or []]
                print(
                    f"[OK] Retrieved {len(pr_numbers)} pull request(s) for {owner}/{repo}: "
                    f"{', '.join(pr_numbers) if pr_numbers else 'none'}"
                )
        except (ConfigurationError, GitHubError) as exc:
            print(f"[FAIL] {exc}")
            return 1

    print("[SUCCESS] GitHub App read-only connection smoke test passed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only GitHub App connection smoke test.")
    parser.add_argument("--owner", help="Optional repository owner to list pull requests.")
    parser.add_argument("--repo", help="Optional repository name to list pull requests.")
    args = parser.parse_args()

    if bool(args.owner) ^ bool(args.repo):
        parser.error("--owner and --repo must be provided together.")

    return asyncio.run(_run_smoke_test(args.owner, args.repo))


if __name__ == "__main__":
    raise SystemExit(main())
