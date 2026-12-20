# Dependency Doctor — Phase 7 Deployment Readiness Audit

## 1. Audited Production Architecture

- **Local Mode (`http://127.0.0.1:8000`)**: Remains on the developer's workstation ([backend/main.py](file:///d:/dependecny-doctor/backend/main.py)). Inspects uncommitted working-tree changes via local Git (`GitPython`).
- **Cloud Mode (`:8001` behind Caddy TLS on `:443`)**: Deployed to AWS EC2 via [Dockerfile](file:///d:/dependecny-doctor/Dockerfile) + [docker-compose.yml](file:///d:/dependecny-doctor/docker-compose.yml). Runs [cloud/main.py](file:///d:/dependecny-doctor/cloud/main.py) (`cloud.main:app`) with:
  - GitHub App JWT (`RS256`) and installation token management ([cloud/github/github_auth.py](file:///d:/dependecny-doctor/cloud/github/github_auth.py), [cloud/github/token_manager.py](file:///d:/dependecny-doctor/cloud/github/token_manager.py)).
  - PKCE GitHub OAuth & extension handoff ([cloud/auth/callback.py](file:///d:/dependecny-doctor/cloud/auth/callback.py), [cloud/routes/auth.py](file:///d:/dependecny-doctor/cloud/routes/auth.py)).
  - In-process Tree-sitter + NetworkX snapshot analysis ([cloud/services/analysis_adapter.py](file:///d:/dependecny-doctor/cloud/services/analysis_adapter.py) calling `backend.routes.analysis.analyze` when `ANALYSIS_IN_PROCESS=true`).
  - Optional explicit user-triggered Google Gemini AI diagnosis ([cloud/agents/doctor_agent.py](file:///d:/dependecny-doctor/cloud/agents/doctor_agent.py) using `google-genai` and `gemini-3.5-flash-lite`; Amazon Bedrock has been completely removed).
- **VS Code Extension**: Reads `dependencyDoctor.localBackendUrl` (default `http://127.0.0.1:8000`) and `dependencyDoctor.cloudBackendUrl` (configurable HTTPS URL or `http://127.0.0.1:8001`) via [configuration.ts](file:///d:/dependecny-doctor/extension/src/types/configuration.ts), never bundles GitHub App or Gemini secrets, and requires explicit modal user consent before sending bearer tokens to any non-loopback origin ([extension.ts](file:///d:/dependecny-doctor/extension/src/extension.ts#L37-L44)).

---

## 2. Audit Findings & Resolutions

| Finding | Severity | Resolution Applied |
| --- | --- | --- |
| Empty 0-byte `docker-compose.yml` & missing root `Dockerfile` / `.dockerignore` / `Caddyfile` | Blocker (Fixed) | Created production `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `docker-compose.local.yml`, and `Caddyfile`. |
| `AnalysisAdapter` defaulted to `use_in_process=False` (calling `http://127.0.0.1:8000` before falling back) | Moderate (Fixed) | Added `ANALYSIS_IN_PROCESS` setting in `cloud/config.py` wired into `cloud/dependencies.py` (`true` in Docker Compose). |
| Cloud `Dockerfile` must bundle shared `backend/core`, `backend/models`, `backend/routes/analysis.py`, `backend/utils/exceptions.py`, plus `tree-sitter` and `networkx` | Blocker (Fixed) | Copied only required shared `backend/` analysis modules into `Dockerfile` and installed `backend/requirements.txt` alongside `cloud/requirements*.txt`. |
| `CORS_ALLOWED_ORIGINS` only accepted JSON lists and omitted `PUBLIC_API_URL` | Moderate (Fixed) | Added `PUBLIC_API_URL`, `APP_ENV`, `ENABLE_DOCS`, comma-separated `CORS_ALLOWED_ORIGINS` parsing, and `get_cors_allowed_origins()` in `cloud/config.py`. |
| Log/error redaction lacked Gemini `AIza...` pattern | Low (Fixed) | Added Gemini API key pattern (`[REDACTED_GEMINI_API_KEY]`) to `cloud/utils/security.py`. |
| `SessionManager`, `_pending_states`, and `InstallationTokenManager` are in-process memory only | Architecture Constraint | Enforced `--workers 1` in `Dockerfile`. Container restarts clear active sessions; VS Code cleanly recovers via `401` -> `signed_out` in `restoreSession()`. |
| `docker` / `podman` / WSL2 not installed on local Windows host | Local Test Blocker | Container build & runtime tests could not run locally on Windows; validated equivalent runtime layout and production config via `pytest`. |

---

## 3. Authentication & Reverse Proxy Compatibility Check

- **OAuth State & PKCE**: Single-use anti-CSRF state (`secrets.token_urlsafe(32)`, 600s TTL) and PKCE S256 handoff codes are verified cleanly across redirects.
- **Session Cookies vs. Bearer Tokens**: Web cookies automatically set `Secure=True` when `GITHUB_CALLBACK_URL` starts with `https://` (`cloud/routes/auth.py#L117-L125`). The VS Code extension uses `Authorization: Bearer <session_token>` stored in VS Code `SecretStorage` with a local loopback callback (`http://127.0.0.1:<ephemeral-port>/callback`).
- **Reverse Proxy Headers**: Uvicorn runs behind Caddy with `--proxy-headers --forwarded-allow-ips *`, while port `8001` is exposed only on `dependency_doctor_internal` (`expose: ["8001"]`) in production so external clients cannot spoof `X-Forwarded-*` headers.
- **Windows Paths & OS Portability**: `cloud/config.py:resolve_private_key_path()` resolves Linux paths cleanly (`/run/secrets/github_app.pem`). `backend/models/api.py` imports `PureWindowsPath` only to reject Windows drive letters in relative snapshot paths and runs identically on Linux.
