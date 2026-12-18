"""Integration tests for health and authentication FastAPI routes."""

from __future__ import annotations

import httpx
import pytest

from cloud.config import Settings, clear_settings_cache
from cloud.dependencies import ServiceContainer
from cloud.main import create_app


@pytest.mark.asyncio
async def test_health_endpoint_without_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_var in (
        "GITHUB_APP_ID",
        "GITHUB_CLIENT_ID",
        "GITHUB_CLIENT_SECRET",
        "GITHUB_APP_SLUG",
        "GITHUB_INSTALLATION_ID",
        "GITHUB_PRIVATE_KEY_PATH",
    ):
        monkeypatch.delenv(env_var, raising=False)
    clear_settings_cache()
    minimal_settings = Settings(_env_file=None)
    services = ServiceContainer.create(settings=minimal_settings)
    app = create_app(settings=minimal_settings, services=services)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.get("/health")
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "ok"
            assert data["github_app_configured"] is False
            assert data["oauth_configured"] is False
    finally:
        await services.close()


@pytest.mark.asyncio
async def test_oauth_web_and_extension_flow_me_and_logout(test_settings: Settings) -> None:
    def api_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": 42, "login": "alice", "name": "Alice"})
        return httpx.Response(404)

    def oauth_handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode("utf-8")
        if "code=expired-code" in body:
            return httpx.Response(
                200,
                json={"error": "bad_verification_code", "error_description": "The code passed is incorrect or expired."},
            )
        return httpx.Response(
            200,
            json={"access_token": "ghu_super_secret_token", "token_type": "bearer"},
        )

    services = ServiceContainer.create(
        settings=test_settings,
        api_transport=httpx.MockTransport(api_handler),
        oauth_transport=httpx.MockTransport(oauth_handler),
    )
    app = create_app(settings=test_settings, services=services)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            # 1. Start web OAuth
            start_resp = await client.get("/auth/github", params={"client": "web"})
            assert start_resp.status_code == 200
            state = start_resp.json()["state"]

            # 2. Invalid state rejected
            bad_cb = await client.get("/auth/github/callback", params={"code": "ok", "state": "bad"})
            assert bad_cb.status_code == 400

            # 3. Valid web callback sets HttpOnly cookie & never returns GitHub token
            cb_resp = await client.get("/auth/github/callback", params={"code": "good", "state": state})
            assert cb_resp.status_code == 200
            cb_data = cb_resp.json()
            assert cb_data["authenticated"] is True
            assert cb_data["user"]["login"] == "alice"
            assert "ghu_super_secret_token" not in cb_resp.text

            # 4. /auth/me works with cookie
            me_resp = await client.get("/auth/me")
            assert me_resp.status_code == 200
            assert me_resp.json()["user"]["login"] == "alice"

            # 5. /auth/logout invalidates session
            logout_resp = await client.post("/auth/logout")
            assert logout_resp.status_code == 200
            assert logout_resp.json()["logged_out"] is True

            me_after = await client.get("/auth/me")
            assert me_after.status_code == 401

            # 6. VS Code extension handoff flow
            ext_start = await client.get(
                "/auth/github",
                params={"client": "vscode", "redirect_uri": "vscode://dependency-doctor.auth/callback"},
            )
            ext_state = ext_start.json()["state"]
            ext_cb = await client.get(
                "/auth/github/callback",
                params={"code": "good", "state": ext_state},
                follow_redirects=False,
            )
            assert ext_cb.status_code == 302
            location = ext_cb.headers["location"]
            assert location.startswith("vscode://dependency-doctor.auth/callback?code=")
            handoff_code = location.split("code=", 1)[1]

            exchange_resp = await client.post(
                "/auth/extension/exchange",
                json={"code": handoff_code},
            )
            assert exchange_resp.status_code == 200
            bearer = exchange_resp.json()["session_token"]
            assert "ghu_super_secret_token" not in exchange_resp.text

            # Single-use code replay rejected
            replay_resp = await client.post("/auth/extension/exchange", json={"code": handoff_code})
            assert replay_resp.status_code == 400

            # Bearer token authenticates /auth/me
            me_bearer = await client.get("/auth/me", headers={"Authorization": f"Bearer {bearer}"})
            assert me_bearer.status_code == 200

            # 7. Setup endpoint returns installation URL
            setup_resp = await client.get("/auth/github/setup")
            assert setup_resp.status_code == 200
            assert "dependency-doctor-test/installations/new" in setup_resp.json()["installation_url"]

            # 8. Expired/invalid GitHub authorization code returns 400
            err_start = await client.get("/auth/github")
            err_state = err_start.json()["state"]
            err_cb = await client.get(
                "/auth/github/callback",
                params={"code": "expired-code", "state": err_state},
            )
            assert err_cb.status_code == 400
    finally:
        await services.close()
