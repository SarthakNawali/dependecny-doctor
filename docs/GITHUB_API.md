# Dependency Doctor — GitHub Cloud Backend API Reference

Base URL (local development): `http://127.0.0.1:8001`  
OpenAPI / Swagger UI: `http://127.0.0.1:8001/docs`

All `/github/*` routes and `/auth/me` require an authenticated application session passed either via:
- `Authorization: Bearer <session_token>` header, or
- `dd_session` `HttpOnly` cookie (set automatically for web OAuth callbacks).

GitHub user tokens, refresh tokens, installation access tokens, and private keys are **never** exposed in any API response.

---

## 1. Health Endpoint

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

## 2. Authentication Endpoints

### `GET /auth/github`

Initiates the GitHub App user OAuth flow with single-use anti-CSRF `state`.

**Query Parameters**
- `client`: `"web"` (default) or `"vscode"`
- `redirect_uri` (optional): Validated `vscode://` or `localhost` redirect URI for extension handoff
- `code_challenge` (optional): PKCE S256 challenge bound to the handoff code
- `redirect`: `false` (default, returns JSON) or `true` (302 redirect)

**Response (`200 OK`)**

```json
{
  "authorization_url": "https://github.com/login/oauth/authorize?client_id=...&redirect_uri=...&state=...",
  "state": "random-url-safe-state"
}
```

### `GET /auth/github/callback`

Exchanges GitHub's authorization `code` for a server-side GitHub user token, verifies `state`, fetches the user profile, and creates a server-side session.

- For `client=web`: sets `dd_session` `HttpOnly` cookie and returns `PublicSessionInfo`.
- For `client=vscode`: redirects to `redirect_uri?code=<single_use_handoff_code>` (or returns `handoff_code` JSON if no `redirect_uri` was supplied).

### `POST /auth/extension/exchange`

Exchanges a short-lived, single-use VS Code extension handoff code for an application bearer session token.

**Request Body**

```json
{
  "code": "single-use-handoff-code",
  "code_verifier": "optional-pkce-verifier"
}
```

**Response (`200 OK`)**

```json
{
  "session_token": "opaque-application-session-token",
  "token_type": "bearer",
  "expires_at": "2026-12-07T11:00:00+00:00",
  "user": {
    "id": 12345,
    "login": "username",
    "name": "Developer Name",
    "email": null,
    "avatar_url": "https://avatars.githubusercontent.com/u/12345",
    "html_url": "https://github.com/username"
  }
}
```

### `GET /auth/github/setup`

Returns (or redirects to with `?redirect=true`) the GitHub App installation URL:
`https://github.com/apps/<GITHUB_APP_SLUG>/installations/new`.

### `GET /auth/me`

Returns the current authenticated user's sanitized session status.

### `POST /auth/logout`

Revokes the current application session and clears the `dd_session` cookie.

---

## 3. Repository Endpoints

### `GET /github/installations`

Lists GitHub App installations accessible to the authenticated user.

### `GET /github/repositories`

Lists repositories accessible to the authenticated user (optionally filtered by `?installation_id=123456`).

**Response (`200 OK`)**

```json
{
  "repositories": [
    {
      "id": 123456,
      "name": "dependency-doctor-demo",
      "full_name": "username/dependency-doctor-demo",
      "owner": "username",
      "private": false,
      "default_branch": "main",
      "description": "Demo repository",
      "language": "TypeScript",
      "html_url": "https://github.com/username/dependency-doctor-demo",
      "size_kb": 120,
      "archived": false
    }
  ],
  "count": 1,
  "warnings": []
}
```

### `GET /github/repositories/{owner}/{repo}`

Retrieves normalized metadata for an authorized repository (optional `?installation_id=`).

### `GET /github/repositories/{owner}/{repo}/branches`

Lists branches and commit SHAs for an authorized repository (optional `?installation_id=`).

---

## 4. Pull Request Endpoints

All PR endpoints accept an optional `?installation_id=` query parameter and verify user repository authorization before accessing repository data.

- `GET /github/repositories/{owner}/{repo}/pulls?state=open|closed|all`
- `GET /github/repositories/{owner}/{repo}/pulls/{number}`
- `GET /github/repositories/{owner}/{repo}/pulls/{number}/files`
- `GET /github/repositories/{owner}/{repo}/pulls/{number}/commits`

### Normalized Changed File Object

```json
{
  "path": "src/auth.ts",
  "previous_path": null,
  "status": "modified",
  "additions": 5,
  "deletions": 2,
  "changes": 7,
  "patch": "@@ -1,3 +1,6 @@ ...",
  "sha": "abc123...",
  "patch_available": true
}
```

---

## 5. Source Snapshot Endpoint (Analysis Input Contract)

### `POST /github/snapshot`

Retrieves immutable `base_files` (at merge-base SHA when available, else target base SHA) and `head_files` (at head commit SHA) along with PR changed file metadata.

**Request Body**

```json
{
  "installation_id": 123456,
  "owner": "username",
  "repository": "dependency-doctor-demo",
  "pull_request_number": 5
}
```

**Response (`200 OK`)**

```json
{
  "source": "github",
  "repository": "username/dependency-doctor-demo",
  "pull_request_number": 5,
  "base_ref": "merge-base-commit-sha",
  "head_ref": "head-commit-sha",
  "target_base_ref": "target-branch-commit-sha",
  "changed_files": [
    {
      "path": "src/auth.ts",
      "status": "modified",
      "previous_path": null,
      "additions": 5,
      "deletions": 2,
      "patch": "@@ -1,3 +1,6 @@ ...",
      "patch_available": true
    }
  ],
  "base_files": {
    "src/auth.ts": "original source code",
    "src/checkout.ts": "dependent source code"
  },
  "head_files": {
    "src/auth.ts": "modified source code",
    "src/checkout.ts": "dependent source code"
  },
  "metadata": {
    "total_files": 2,
    "base_files_count": 2,
    "head_files_count": 2,
    "changed_files_count": 1,
    "snapshot_complete": true,
    "comparison_mode": "merge_base",
    "warnings": [],
    "skipped_files": [],
    "repository_size_kb": 120,
    "tree_truncated": false,
    "files_truncated": false
  }
}
```

**Common Error Statuses**
- `401`: Missing, invalid, or expired session / GitHub authentication failure
- `403`: Unauthorized installation or repository, or suspended installation
- `404`: Repository or pull request not found
- `413`: Repository exceeds `MAX_REPOSITORY_SIZE_MB`
- `422`: Invalid owner/repository/PR parameter format
- `429`: GitHub API rate limit exceeded (includes `Retry-After` header when provided)
- `502` / `504`: Upstream GitHub network error or timeout
