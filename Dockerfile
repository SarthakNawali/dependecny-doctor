# Production container for Dependency Doctor Cloud Backend (FastAPI + GitHub + Analysis + Gemini AI)
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    CLOUD_API_HOST=0.0.0.0 \
    CLOUD_API_PORT=8001 \
    ANALYSIS_IN_PROCESS=true

WORKDIR /app

# Install CA certificates needed for HTTPS connections to GitHub and Google Gemini APIs
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install Python runtime dependencies for cloud API, shared core analyzer, and Gemini AI
COPY backend/requirements.txt ./backend/requirements.txt
COPY cloud/requirements.txt ./cloud/requirements.txt
COPY cloud/requirements-ai.txt ./cloud/requirements-ai.txt

RUN python -m pip install --upgrade pip \
    && python -m pip install --no-cache-dir \
        -r backend/requirements.txt \
        -r cloud/requirements.txt \
        -r cloud/requirements-ai.txt \
    && python -m pip uninstall -y pytest pytest-asyncio 2>/dev/null || true

# Copy only the cloud service and required shared analysis modules
COPY cloud ./cloud
COPY backend/__init__.py ./backend/__init__.py
COPY backend/core ./backend/core
COPY backend/models ./backend/models
COPY backend/routes/__init__.py ./backend/routes/__init__.py
COPY backend/routes/analysis.py ./backend/routes/analysis.py
COPY backend/utils/__init__.py ./backend/utils/__init__.py
COPY backend/utils/exceptions.py ./backend/utils/exceptions.py

# Create non-root user and empty secrets mount directory
RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /run/secrets \
    && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import json, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=3); data = json.loads(r.read().decode()); assert r.status == 200 and data.get('status') == 'ok'"]

# Single Uvicorn worker is required while sessions, OAuth states, and installation tokens are in memory.
# Development reload is disabled; --proxy-headers trusts the Caddy proxy on the private Docker network.
CMD ["python", "-m", "uvicorn", "cloud.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
