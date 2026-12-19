"""Dependency Doctor analysis API. Run with python -m backend.main."""

from fastapi import FastAPI

from backend.config import Settings
from backend.routes import agent, github, health, local
from backend.utils.exceptions import register_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    application = FastAPI(title=f"{cfg.APP_NAME} Analysis API", version="1.0.0")
    application.state.settings = cfg
    register_handlers(application)
    application.include_router(health.router)
    application.include_router(local.router)
    application.include_router(github.router)
    application.include_router(agent.router)
    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    settings = app.state.settings
    uvicorn.run(app, host=settings.BACKEND_HOST, port=settings.BACKEND_PORT)
