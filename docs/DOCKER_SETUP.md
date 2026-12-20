# Dependency Doctor — Docker & Local Container Setup

## 1. Files Used

- [Dockerfile](file:///d:/dependecny-doctor/Dockerfile): Non-root `python:3.13-slim-bookworm` image containing `cloud/` and only the shared static-analysis slice of `backend/` (`core`, `models`, `routes/analysis.py`, `utils/exceptions.py`). Runs single-worker Uvicorn without `--reload`.
- [.dockerignore](file:///d:/dependecny-doctor/.dockerignore): Excludes `.env*`, `*.pem`, `*.key`, `secrets/`, `.venv/`, `extension/`, `node_modules/`, `tests/`, `docs/`, and caches so secrets and dev artifacts never enter the build context.
- [docker-compose.yml](file:///d:/dependecny-doctor/docker-compose.yml): Production stack (`cloud` on internal bridge network + `caddy` terminating HTTPS on `80`/`443`).
- [docker-compose.local.yml](file:///d:/dependecny-doctor/docker-compose.local.yml): Local HTTP testing override binding `127.0.0.1:8001` (or `${CLOUD_HOST_PORT:-8001}`).
- [Caddyfile](file:///d:/dependecny-doctor/Caddyfile): Automatic HTTPS for `{$PUBLIC_DOMAIN}`, 64 MB body limit, security headers, and redacted access logs.

---

## 2. Required Environment Variables

Create an ignored `.env` file on the target host from [.env.example](file:///d:/dependecny-doctor/.env.example). Keep the GitHub App PEM file outside Git (for example `./secrets/github_app.pem` with `chmod 600` on Linux).

Mandatory variables for cloud production:

- `APP_ENV=production`
- `PUBLIC_DOMAIN=api.your-domain.example.com` *(real DNS record pointing at the EC2 host)*
- `PUBLIC_API_URL=https://api.your-domain.example.com`
- `GITHUB_CALLBACK_URL=https://api.your-domain.example.com/auth/github/callback`
- `GITHUB_APP_ID`
- `GITHUB_CLIENT_ID`
- `GITHUB_CLIENT_SECRET`
- `GITHUB_APP_SLUG`
- `GITHUB_PRIVATE_KEY_HOST_PATH=./secrets/github_app.pem` *(mounted read-only to `/run/secrets/github_app.pem`)*
- `SESSION_SECRET` *(generate with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`) *
- `ANALYSIS_IN_PROCESS=true`
- `AI_ENABLED=true` *(or `false` to disable Gemini)*
- `GEMINI_API_KEY` and `GEMINI_MODEL_ID=gemini-3.5-flash-lite` *(when `AI_ENABLED=true`)*

---

## 3. Local Docker Testing Commands (No TLS Required)

If another service already uses port `8001`, set `$env:CLOUD_HOST_PORT = "18001"` (PowerShell) or `CLOUD_HOST_PORT=18001` (Bash) first.

```powershell
# Build the cloud image
docker compose -f docker-compose.local.yml build

# Start container bound to 127.0.0.1:8001 (or CLOUD_HOST_PORT)
docker compose -f docker-compose.local.yml up -d

# Check container status & health
docker compose -f docker-compose.local.yml ps
Invoke-RestMethod http://127.0.0.1:8001/health

# Verify no .env or .pem files were baked into the image layers
docker run --rm dependency-doctor-cloud-local ls -la /app /app/cloud

# Verify OpenAPI schema
Invoke-RestMethod http://127.0.0.1:8001/openapi.json | Select-Object openapi

# Restart behavior check
docker compose -f docker-compose.local.yml restart cloud

# View logs / tear down
docker compose -f docker-compose.local.yml logs --tail 50 cloud
docker compose -f docker-compose.local.yml down
```

---

## 4. Production Docker Compose Commands (EC2 + Caddy HTTPS)

```bash
# Build and start detached production stack
docker compose build --pull
docker compose up -d

# Verify health through HTTPS domain
curl -fsS "https://${PUBLIC_DOMAIN}/health"
```
