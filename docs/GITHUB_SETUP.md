# Dependency Doctor — GitHub Integration Setup Guide

This guide covers configuring, running, and testing the **Dependency Doctor Cloud Backend** for GitHub App authentication, repository retrieval, pull request inspection, and source snapshot generation.

---

## 1. GitHub App Configuration

The backend integrates with GitHub via a **GitHub App** using least-privilege, read-only permissions.

### Required Repository Permissions

Configure these permissions in your GitHub App settings (**Settings -> Developer settings -> GitHub Apps -> Permissions & events**):

| Permission | Access | Purpose |
| --- | --- | --- |
| **Contents** | Read-only | Retrieve repository trees, blobs, and file snapshots at immutable commit SHAs |
| **Pull requests** | Read-only | Read PR metadata, changed files, diff patches, and commits |
| **Metadata** | Read-only | Access basic repository metadata and installation details |

Do **not** enable write permissions unless a future documented feature requires them.

### Callback & Setup URLs

- **Callback URL (User OAuth)**: `http://127.0.0.1:8001/auth/github/callback`
- **Setup URL (Optional)**: `http://127.0.0.1:8001/auth/github/setup`
- Enable **Request user authorization (OAuth) during installation** if desired.

### Retrieving Credentials & Installation ID

From your GitHub App settings page:
1. **App ID** (`GITHUB_APP_ID`) — listed under *About*.
2. **Client ID** (`GITHUB_CLIENT_ID`) and **Client Secret** (`GITHUB_CLIENT_SECRET`) — under *OAuth credentials*.
3. **App Slug** (`GITHUB_APP_SLUG`) — URL slug from `https://github.com/apps/<slug>`.
4. **Private Key** (`GITHUB_PRIVATE_KEY_PATH`) — generate and download the `.pem` file into the project root (excluded by `.gitignore`).
5. **Installation ID** (`GITHUB_INSTALLATION_ID`, optional for local smoke tests) — visible in the browser URL after installing the app on your account/org (`https://github.com/settings/installations/<INSTALLATION_ID>`).

---

## 2. Environment Variables

Copy `cloud/.env.example` to `cloud/.env` (or root `.env`). Never commit `.env` or `.pem` files.

```env
GITHUB_APP_ID=
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
GITHUB_APP_SLUG=
GITHUB_INSTALLATION_ID=
GITHUB_PRIVATE_KEY_PATH=dependency-doctor.private-key.pem

GITHUB_API_URL=https://api.github.com
GITHUB_CALLBACK_URL=http://127.0.0.1:8001/auth/github/callback

CLOUD_API_HOST=127.0.0.1
CLOUD_API_PORT=8001
LOCAL_API_URL=http://127.0.0.1:8000

SESSION_SECRET=replace-with-a-long-random-secret
SESSION_EXPIRY_MINUTES=60

GITHUB_REQUEST_TIMEOUT=30
MAX_REPOSITORY_SIZE_MB=50
MAX_SOURCE_FILE_SIZE_KB=512
MAX_SOURCE_FILES=2000
GITHUB_WEBHOOK_SECRET=
LOG_LEVEL=INFO
```

`cloud/config.py` resolves `.env` from both `cloud/.env` and the repository root `.env`, and resolves `GITHUB_PRIVATE_KEY_PATH` independently of your current working directory on both Windows and Linux.

---

## 3. Root Virtual Environment Setup

Use the existing root `.venv` virtual environment (do not create nested virtual environments inside `cloud/` or `backend/`).

### Windows PowerShell

```powershell
# Activate root virtual environment
.\.venv\Scripts\Activate.ps1

# Install cloud backend dependencies
.\.venv\Scripts\python.exe -m pip install -r cloud\requirements.txt
```

### Linux / macOS

```bash
source .venv/bin/activate
python -m pip install -r cloud/requirements.txt
```

---

## 4. Starting the Cloud Backend

Run from the project root (`d:\dependecny-doctor`):

### Windows PowerShell

```powershell
.\.venv\Scripts\python.exe -m uvicorn cloud.main:app --host 127.0.0.1 --port 8001 --reload
```

### Linux / macOS

```bash
python -m uvicorn cloud.main:app --host 127.0.0.1 --port 8001 --reload
```

Interactive Swagger documentation is available at:
- `http://127.0.0.1:8001/docs`
- `http://127.0.0.1:8001/redoc`

---

## 5. Testing

### Automated Mocked Test Suite (No Live Credentials Required)

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Manual Read-Only GitHub Connection Smoke Test (Live Credentials)

Run manually when `.env` and the `.pem` key are configured:

```powershell
.\.venv\Scripts\python.exe scripts\test_github_connection.py
.\.venv\Scripts\python.exe scripts\test_github_connection.py --owner <owner> --repo <repo>
```

The smoke test never prints JWTs or installation tokens.

---

## 6. Authentication Workflow

1. Client calls `GET /auth/github` (or `GET /auth/github?client=vscode&redirect_uri=...&code_challenge=...` for the VS Code extension).
2. User authorizes the GitHub App in their browser on `github.com`.
3. GitHub redirects to `GET /auth/github/callback?code=...&state=...`.
4. The backend validates the single-use anti-CSRF `state`, exchanges the authorization `code` server-side, fetches `GET /user`, and creates an in-memory server-side session (`UserSession`) holding the user's GitHub OAuth token.
5. For web clients, an `HttpOnly`, `SameSite=Lax` cookie (`dd_session`) is set. For VS Code extension clients, only a short-lived single-use `handoff_code` is returned, which the extension exchanges via `POST /auth/extension/exchange` (with PKCE `code_verifier`) for an application bearer `session_token`.
6. GitHub user tokens, refresh tokens, installation tokens, and private keys are **never** returned to clients.

---

## 7. Troubleshooting

| Error | Likely Cause | Resolution |
| --- | --- | --- |
| `GITHUB_PRIVATE_KEY_PATH` not found | Missing `.pem` file or wrong relative path | Verify `GITHUB_PRIVATE_KEY_PATH` in `.env` points to the `.pem` file |
| `401 Unauthorized` on `/app/installations/...` | Invalid App ID or system clock drift | Verify `GITHUB_APP_ID` and sync OS clock |
| `403` installation not accessible | User has not installed or lacks access to that installation ID | Visit `/auth/github/setup` to install the App on the target account/org |
| `429` rate limit exceeded | GitHub API rate limit hit | Wait for `Retry-After` seconds shown in the response header |
| `413` repository too large | Repo size exceeds `MAX_REPOSITORY_SIZE_MB` | Adjust `MAX_REPOSITORY_SIZE_MB` in `.env` if appropriate |

---

## 8. Known Limitations (Hackathon MVP)

- **In-memory session store**: `cloud/auth/sessions.py` stores sessions and OAuth states in process memory. This is intended for single-instance local development and must be replaced with Redis or a persistent store for multi-instance production deployments.
- **Language scope in snapshots**: `RepositoryFetcher` prioritizes `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs`, `.json` (plus `package.json` and `tsconfig.json`) and skips lockfiles, binaries, `node_modules/`, and sensitive files (`.env*`, `*.pem`, `*.key`).
- **GitHub API caps**: GitHub limits PR changed files to 3,000, PR commits to 250, and may omit oversized diff patches or truncate very large Git trees. Incomplete snapshots are explicitly reported in `metadata.snapshot_complete` and `metadata.warnings`.

---

## 9. Integration Notes

### For Developer 1 (Local Analysis Engine & AI Agents)

- The cloud snapshot contract is implemented as `cloud.github.models.RepositorySnapshot` and documented in `shared/schemas/repository-snapshot.json`.
- Your AI router in `cloud/routes/agent.py` (exporting `router`) will be mounted automatically by `cloud/main.py` when implemented.
- Never pass private repository source code to Google Gemini without explicit user/tenant authorization checks.

### For VS Code Extension Integration

1. Call `GET /auth/github?client=vscode&redirect_uri=vscode://dependency-doctor.auth/callback&code_challenge=<S256>` and open `authorization_url` in the system browser.
2. Handle the URI callback (`code=<handoff_code>`), then call `POST /auth/extension/exchange` with `{"code": "<handoff_code>", "code_verifier": "<verifier>"}`.
3. Store the returned `session_token` in VS Code `SecretStorage` and send `Authorization: Bearer <session_token>` on `/github/*` and `/auth/me` requests.
