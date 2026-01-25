from __future__ import annotations

from fastapi import FastAPI

from app.api.routes_profiles import router as profiles_router
from app.api.routes_policies import router as policies_router
from app.api.routes_reviews import router as reviews_router
from app.infrastructure.db import init_db


def create_app() -> FastAPI:
    app = FastAPI(title="Sentinel")
    app.include_router(profiles_router)
    app.include_router(policies_router)
    app.include_router(reviews_router)

    @app.on_event("startup")
    def _startup() -> None:
        init_db()

    return app


app = create_app()
