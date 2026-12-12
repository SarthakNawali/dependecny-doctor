# Dependency Doctor — GitHub Cloud Backend API Reference

Base URL (local development): `http://127.0.0.1:8001`  
OpenAPI / Swagger UI: `http://127.0.0.1:8001/docs`

---

## 1. Architecture Overview

The GitHub integration layer in `cloud/github/` and `cloud/auth/` separates authentication, transport, authorization, pull request validation, and snapshot orchestration:

- **`cloud/github/github_auth.py` (`GitHubAppAuth`)**: Generates RS256 GitHub App JWTs (max 10-minute lifetime with clock-skew compensation).
- **`cloud/github/token_manager.py` (`InstallationTokenManager`)**: Exchanges JWTs for installation tokens, caches per `(installation_id, permissions, repositories)`, refreshes proactively before expiry, and coalesces concurrent refreshes.
- **`cloud/github/github_api.py` (`GitHubAPIClient`)**: Pooled async `httpx` REST client with `Link`-header pagination, rate-limit handling, bounded idempotent retries, and outbound URL/redirect security checks.
- **`cloud/github/installation.py` (`InstallationService`)**: Verifies user-level installation and repository access before any installation token is used.
- **`cloud/github/pull_requests.py` (`PullRequestService`)**: Retrieves, normalizes, and validates pull requests, changed files, patches, commits, merge-base SHAs, consistency across revisions, and normalized intermediate analysis inputs.
- **`cloud/auth/`**: Manages GitHub user OAuth (`callback.py`), server-side sessions & PKCE extension handoff (`sessions.py`), and authorization dependencies (`permissions.py`).

All `/github/*` routes and `/auth/me` require an authenticated application session passed either via:
- `Authorization: Bearer <session_token>` header, or
- `dd_session` `HttpOnly` cookie (set automatically for web OAuth callbacks).

GitHub user tokens, refresh tokens, installation access tokens, and private keys are **never** exposed in any API response.

---

## 2. Health Endpoint

### `GET /health`

Returns basic service readiness without leaking credentials or private configuration.

**Response (`200 OK`)**

```json
{
  "status": "ok",
  "service": "dependency-doctor-cloud",
  "version": "0.1.0",
  "github_app_configured": true,
  "oauth_configured": true
}
```

---

## 3. Authentication Endpoints

### `GET /auth/github`

Initiates the GitHub App user OAuth flow with single-use anti-CSRF `state`.

**Query Parameters**
- `client`: `"web"` (default) or `"vscode"`
- `redirect_uri` (optional): Validated `vscode://` or `localhost` redirect URI for extension handoff
- `code_challenge` (optional): PKCE S256 challenge bound to the handoff code
- `redirect`: `false` (default, returns JSON) or `true` (302 redirect)

### `GET /auth/github/callback`

Exchanges GitHub's authorization `code` for a server-side GitHub user token, verifies `state`, fetches `/user`, and creates a server-side session.

### `POST /auth/extension/exchange`

Exchanges a short-lived, single-use VS Code extension handoff code (`{"code": "...", "code_verifier": "..."}`) for an application bearer `session_token`.

### `GET /auth/github/setup`

Returns (or redirects to with `?redirect=true`) `https://github.com/apps/<GITHUB_APP_SLUG>/installations/new`.

### `GET /auth/me` & `POST /auth/logout`

Inspect the current sanitized session or revoke it.

---

## 4. Repository Endpoints

- `GET /github/installations` — Lists GitHub App installations accessible to the authenticated user.
- `GET /github/repositories?installation_id=...` — Lists normalized repositories accessible to the user.
- `GET /github/repositories/{owner}/{repo}?installation_id=...` — Retrieves normalized repository metadata.
- `GET /github/repositories/{owner}/{repo}/branches?installation_id=...` — Lists branches and commit SHAs.

---

## 5. Pull Request Retrieval & Validation Endpoints

All pull request endpoints enforce user and installation authorization before calling GitHub, accept an optional `?installation_id=` query parameter, and validate `owner`, `repo`, and positive integer `number`.

### `GET /github/repositories/{owner}/{repo}/pulls`

Lists pull requests for an authorized repository.

**Query Parameters**
- `state`: `"open"` (default), `"closed"`, or `"all"`
- `sort`: `"created"`, `"updated"` (default), `"popularity"`, or `"long-running"`
- `direction`: `"asc"` or `"desc"` (default)
- `installation_id` (optional): Positive integer installation ID

### `GET /github/repositories/{owner}/{repo}/pulls/{number}`

Retrieves normalized pull request metadata (`PullRequestInfo`), including `body`, `author`, `base`, `head`, `merge_base_sha`, `merge_base_resolved`, `is_fork`, `additions`, `deletions`, `commits_count`, and `changed_files_count`.

- Uses immutable commit SHAs (`compare/{base_sha}...{head_sha}`) to resolve `merge_base_sha`.
- When merge-base cannot be resolved, sets `merge_base_sha: null` and `merge_base_resolved: false` with an explicit warning (never silently substituting the target base SHA).

### `GET /github/repositories/{owner}/{repo}/pulls/{number}/files`

Retrieves paginated changed files (`PullRequestFilesResult`) with `path`, `previous_path` (for renames), `status` (`"removed"` normalized to `"deleted"`, unknown statuses preserved safely), `additions`, `deletions`, `changes`, `patch` (nullable), `sha`, `patch_available`, `truncated`, and `duplicate_paths_detected`.

### `GET /github/repositories/{owner}/{repo}/pulls/{number}/commits`

Retrieves paginated pull request commits (`PullRequestCommitsResult`) and flags `truncated: true` with a warning when GitHub's 250-commit limit is reached or commit count mismatches PR metadata.

### `GET /github/repositories/{owner}/{repo}/pulls/{number}/diff`

Retrieves consistent PR commit references and changed-file diff patches (`PullRequestDiffResult`). Re-checks base/head SHAs after fetching files and performs a bounded retry (or raises `409 Conflict`) if the PR was updated mid-retrieval.

### `GET /github/repositories/{owner}/{repo}/pulls/{number}/validate`

Runs full validation (`PullRequestValidationResult`):
- Repository and PR ownership verification
- Changed-file completeness and duplicate-path detection
- Commit-list completeness
- Patch availability tracking (`missing_patches`)
- Merge-base resolution status
- Base/head commit SHA stability check across reads

**Response Example (`200 OK`)**

```json
{
  "valid": true,
  "repository": "SarthakNawali/money",
  "pull_request_number": 1,
  "state": "open",
  "draft": false,
  "merged": false,
  "is_fork": false,
  "target_base_ref": "target-base-commit-sha",
  "base_ref": "merge-base-commit-sha",
  "head_ref": "head-commit-sha",
  "changed_files_complete": true,
  "commits_complete": true,
  "merge_base_resolved": true,
  "references_stable": true,
  "duplicate_paths_detected": false,
  "missing_patches": [],
  "warnings": [],
  "errors": []
}
```

### `GET /github/repositories/{owner}/{repo}/pulls/{number}/analysis-input`

Prepares the normalized intermediate PR contract (`PullRequestAnalysisInput`) prior to full repository snapshot retrieval:

```json
{
  "source": "github",
  "repository": "SarthakNawali/money",
  "pull_request_number": 1,
  "pull_request": {
    "title": "Test Dependency Doctor integration",
    "state": "open",
    "draft": false,
    "base_branch": "main",
    "head_branch": "test/dependency-doctor",
    "author": "SarthakNawali"
  },
  "target_base_ref": "target-base-commit-sha",
  "base_ref": "merge-base-commit-sha",
  "head_ref": "head-commit-sha",
  "summary": {
    "changed_files": 1,
    "additions": 2,
    "deletions": 1,
    "commits": 1
  },
  "changed_files": [
    {
      "path": "src/example.ts",
      "previous_path": null,
      "status": "modified",
      "additions": 2,
      "deletions": 1,
      "patch": "@@ example patch @@",
      "patch_available": true
    }
  ],
  "metadata": {
    "changed_files_complete": true,
    "commits_complete": true,
    "merge_base_resolved": true,
    "references_stable": true,
    "warnings": []
  }
}
```

---

## 6. Pagination, Limits & Error Handling

### Pagination & GitHub API Limits
- `GitHubAPIClient.paginate()` follows RFC 8288 `Link: <...>; rel="next"` headers, validating each `next` URL against approved HTTPS GitHub hosts without forwarding `Authorization` to untrusted hosts.
- **Changed files limit**: GitHub's `/pulls/{number}/files` endpoint returns at most **3,000** files; `truncated` is set to `true` when reached or when counts disagree with PR metadata.
- **Commits limit**: GitHub's `/pulls/{number}/commits` endpoint returns at most **250** commits; `truncated` is set to `true` when reached or when counts disagree.
- **Omitted patches**: Large diffs or binary files may have `patch: null`; `patch_available` is set to `false` with a warning rather than failing.

### Error Status Codes
- `400`: Invalid PR number, state/sort parameters, or malformed GitHub request
- `401`: Missing, invalid, or expired session / GitHub authentication failure
- `403`: Unauthorized installation/repository, cross-user access attempt, or suspended installation
- `404`: Repository, PR, or resource not found
- `409`: PR base/head SHAs changed during multi-step retrieval (`pull_request_consistency_error`)
- `413`: Repository exceeds `MAX_REPOSITORY_SIZE_MB` (on snapshot endpoint)
- `422`: Validation failure (invalid identifier format or mismatched PR repository)
- `429`: GitHub rate limit exceeded (returns `Retry-After` header when provided)
- `502` / `504`: Upstream GitHub error or timeout

---

## 7. Verification Commands

### Automated Mocked Tests (No Live Credentials Required)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/test_pull_requests.py -v
.\.venv\Scripts\python.exe -m pytest tests/integration/test_pull_request_routes.py -v
.\.venv\Scripts\python.exe -m pytest -v
```

### Live Read-Only Smoke Tests (Configured `.env` Required)

```powershell
.\.venv\Scripts\python.exe scripts\test_github_connection.py --owner SarthakNawali --repo money
.\.venv\Scripts\python.exe scripts\test_pull_requests.py --owner SarthakNawali --repo money
.\.venv\Scripts\python.exe scripts\test_pull_requests.py --owner SarthakNawali --repo money --pr <PR_NUMBER>
```

---

## 8. Integration with Repository Snapshot Service (`POST /github/snapshot`)

The snapshot service (`cloud/github/repository_fetcher.py`) consumes `PullRequestService.get_pull_request(...)` and `list_pull_request_files(...)` using the immutable `merge_base_sha` / `base_sha` and `head_sha` values validated in this phase to fetch `base_files` and `head_files` for Developer 1's analysis engine (schema documented in `shared/schemas/repository-snapshot.json`).
