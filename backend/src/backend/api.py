from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from backend.application_routes import router as applications_router
from backend.config import Settings
from backend.dashboard import router as dashboard_router
from backend.db import engine_for
from backend.errors import Problem
from backend.forms import RateLimit
from backend.job_routes import router as jobs_router
from backend.pipeline_routes import router as pipeline_router
from backend.staff_routes import router as staff_router
from backend.storage import Storage, SupabaseStorage
from backend.supabase_auth import Auth, SupabaseAuth


def create_app(
    settings: Settings, auth: Auth | None = None, storage: Storage | None = None
) -> FastAPI:
    engine = engine_for(settings.database_url) if settings.database_url else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    app = FastAPI(title="Strawcas HR", lifespan=lifespan)
    app.state.settings = settings
    app.state.auth = auth or SupabaseAuth(settings)
    app.state.storage = storage or SupabaseStorage(settings)
    app.state.rate_limit = RateLimit(settings.submission_limit, settings.submission_window_seconds)
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False) if engine else None

    @app.exception_handler(Problem)
    def problem(_request: Request, error: Problem) -> JSONResponse:
        return JSONResponse({"detail": error.detail}, status_code=error.status)

    @app.exception_handler(SQLAlchemyError)
    def database_unavailable(_request: Request, _error: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            {"detail": "The request could not be saved or loaded."}, status_code=503
        )

    @app.exception_handler(RequestValidationError)
    def invalid(_request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            {
                "detail": "Check the required fields.",
                "fields": [item["loc"] for item in error.errors()],
            },
            status_code=422,
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    for router in (
        staff_router,
        jobs_router,
        applications_router,
        pipeline_router,
        dashboard_router,
    ):
        app.include_router(router)
    return app
