"""FastAPI route modules for the Dependency Doctor cloud backend."""

from cloud.routes.auth import router as auth_router
from cloud.routes.health import router as health_router
from cloud.routes.pull_requests import router as pull_requests_router
from cloud.routes.repositories import router as repositories_router

__all__ = [
    "auth_router",
    "health_router",
    "pull_requests_router",
    "repositories_router",
]
