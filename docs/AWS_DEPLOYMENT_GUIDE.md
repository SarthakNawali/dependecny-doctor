# Dependency Doctor — AWS EC2 Production Deployment Guide

## 1. Deployment Scope

- **Local Analysis Backend (`:8000`)**: Stays on each developer's workstation (required to inspect uncommitted local Git repositories). Do **not** deploy `backend.main` separately to AWS.
- **Cloud Backend (`:8001` behind Caddy `:443`)**: Deployed on a single AWS EC2 Ubuntu Linux instance using [docker-compose.yml](file:///d:/dependecny-doctor/docker-compose.yml). Uses Google Gemini (`google-genai`) when `AI_ENABLED=true`; Amazon Bedrock and IAM Bedrock roles are **not** used.

---

## 2. AWS Prerequisites & Security Group

1. **EC2 Instance**: `t3.small` or `t3.medium` (Ubuntu 24.04 LTS, `x86_64`, 20 GB gp3 EBS root volume).
   - Why 2+ GB RAM (`t3.small`+): Tree-sitter parsing + NetworkX graph construction for 2,000-file snapshots + Python FastAPI/Uvicorn.
2. **Elastic IP + DNS**: Attach an Elastic IP and create a DNS `A` record (`api.your-domain.example.com`) pointing to it before starting Caddy so Let's Encrypt ACME verification succeeds.
3. **EC2 Security Group Inbound Rules**:
   - `22/tcp` (SSH): Restricted to your admin IP CIDR only.
   - `80/tcp` (HTTP): `0.0.0.0/0` (Caddy ACME HTTP-01 challenge + HTTP-to-HTTPS redirect).
   - `443/tcp` (HTTPS): `0.0.0.0/0` (Public Caddy reverse proxy endpoint).
   - **Do NOT open port `8001` publicly.** Docker Compose binds `cloud:8001` strictly to `dependency_doctor_internal`.
4. **Outbound Rules**: Allow `443/tcp` outbound to `api.github.com`, `github.com`, `generativelanguage.googleapis.com`, and ACME endpoints.

---

## 3. Server Provisioning & Startup (Ubuntu EC2)

1. Install Docker Engine and the Docker Compose plugin on Ubuntu (`docker.io` / official Docker APT repository).
2. Clone the repository and prepare runtime secrets outside Git:
   ```bash
   mkdir -p secrets
   # Copy GitHub App .pem securely via scp, then lock down permissions:
   chmod 600 secrets/github_app.pem
   cp .env.example .env
   chmod 600 .env
   ```
3. Populate `.env` with production values (`APP_ENV=production`, `PUBLIC_DOMAIN`, `PUBLIC_API_URL`, `GITHUB_CALLBACK_URL=https://<domain>/auth/github/callback`, `GITHUB_PRIVATE_KEY_HOST_PATH=./secrets/github_app.pem`, `ANALYSIS_IN_PROCESS=true`, strong `SESSION_SECRET`, GitHub App credentials, and `GEMINI_API_KEY`).
4. Start the stack:
   ```bash
   docker compose build
   docker compose up -d
   docker compose ps
   curl -fsS "https://<your-domain>/health"
   ```

---

## 4. GitHub App OAuth Migration Steps

In **GitHub Settings → Developer settings → GitHub Apps → Your App**:
1. Add (or update) **Callback URL** to:
   `https://<your-domain>/auth/github/callback`
2. Verify **Request user authorization (OAuth) during installation** matches your desired flow.
3. Keep Client ID, Client Secret, and private key in the EC2 `.env` and `./secrets/github_app.pem` (never commit them).

---

## 5. VS Code Extension Configuration

Developers keep default local settings and point only Cloud Backend URL to the EC2 HTTPS endpoint in VS Code Settings (`settings.json`):

```json
{
  "dependencyDoctor.localBackendUrl": "http://127.0.0.1:8000",
  "dependencyDoctor.cloudBackendUrl": "https://<your-domain>",
  "dependencyDoctor.enableAIDiagnosis": true
}
```

On the first authenticated GitHub action or diagnosis against `https://<your-domain>`, the extension prompts the user with a modal trust confirmation before sending bearer tokens ([extension.ts](file:///d:/dependecny-doctor/extension/src/extension.ts#L37-L44)).

---

## 6. Operational Limitations & Session Behavior

- **In-memory session store**: `_sessions`, `_handoffs`, `_pending_states`, and installation access tokens live in single-worker Uvicorn memory (`--workers 1`).
- Container restarts log out active extension sessions; clicking **Connect GitHub** re-authenticates in seconds via PKCE. Scaling past 1 worker/instance requires replacing [sessions.py](file:///d:/dependecny-doctor/cloud/auth/sessions.py) with Redis.

---

## 7. Rollback Procedure

```bash
# 1. Inspect previous commits / images
git log --oneline -5

# 2. Check out last known-good commit and rebuild
git checkout <previous-known-good-tag-or-sha>
docker compose build
docker compose up -d --force-recreate

# 3. Verify health
curl -fsS "https://<your-domain>/health"
```

---

## 8. Expected Operating Costs & Cost Controls

- **EC2 Compute**: Single `t3.small` (~2 vCPU, 2 GB RAM, ~$15/month on-demand in `us-east-1`) + 20 GB gp3 EBS (~$1.60/month) + Elastic IP (no hourly charge while attached to a running instance).
- **TLS Certificates**: Free automated Let's Encrypt certificates via Caddy (`caddy_data` volume).
- **Google Gemini API**: Default model `gemini-3.5-flash-lite` is invoked **only** on explicit user clicks (`POST /agent/diagnose`), with prompt size capped at 24,000 chars (`prompts.py`), `MAX_CASES=12`, and timeout `AI_TIMEOUT_SECONDS=30`. Set `AI_ENABLED=false` to disable Gemini costs completely while preserving full static PR analysis.

---

## 9. Current Deployment Verdict & Remaining Blockers

- **Verdict**: **CONDITIONAL GO**
- **Remaining Blockers Before Live AWS Go-Live**:
  1. **Local Docker Build Verification Pending**: Docker Engine is not installed on the local Windows build machine, so `docker build` / `docker compose up` must be executed and verified on Ubuntu EC2 (or a Docker-enabled host) first.
  2. **Production Domain & DNS**: Acquire/assign a public domain and point its DNS `A` record to the EC2 Elastic IP for Caddy HTTPS certificates and `GITHUB_CALLBACK_URL`.
  3. **In-Memory Session Persistence (Single-Node MVP)**: Acceptable for hackathon/single-EC2 demos with `--workers 1`; multi-instance HA requires Redis later.
