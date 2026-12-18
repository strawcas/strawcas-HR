from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from backend.account_routes import router as account_router
from backend.ai_quota import Quota
from backend.ai_telemetry import Record, recorder
from backend.application_routes import router as applications_router
from backend.billing_catalog import catalog_for
from backend.billing_routes import router as billing_router
from backend.config import Settings
from backend.dashboard import router as dashboard_router
from backend.db import engine_for
from backend.demo_routes import router as demo_router
from backend.errors import Problem
from backend.extraction_routes import router as extraction_router
from backend.forms import RateLimit
from backend.hostinger_smtp import HostingerSMTP, SendConfirmation
from backend.job_routes import router as jobs_router
from backend.openrouter import OpenRouter, RateLimited
from backend.paddle_client import Paddle
from backend.pipeline_routes import router as pipeline_router
from backend.screening_routes import router as screening_router
from backend.staff_routes import router as staff_router
from backend.storage import Storage, SupabaseStorage
from backend.supabase_auth import Auth, SupabaseAuth


def create_app(
    settings: Settings,
    auth: Auth | None = None,
    storage: Storage | None = None,
    *,
    openrouter: OpenRouter | None = None,
    paddle: Paddle | None = None,
    ai_record: Record | None = None,
    send_demo_confirmation: SendConfirmation | None = None,
) -> FastAPI:
    engine = engine_for(settings.database_url) if settings.database_url else None
    catalog = catalog_for(settings)
    if paddle is None and catalog:
        paddle = Paddle(settings, catalog)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if paddle is not None:
                paddle.http.close()
            if engine is not None:
                engine.dispose()

    app = FastAPI(title="Strawcas HR", lifespan=lifespan)
    app.state.settings = settings
    app.state.paddle = paddle
    app.state.auth = auth or SupabaseAuth(settings)
    app.state.storage = storage or SupabaseStorage(settings)
    app.state.rate_limit = RateLimit(settings.submission_limit, settings.submission_window_seconds)
    app.state.session_factory = (
        sessionmaker(
            engine,
            expire_on_commit=False,
            info={"billing_environment": settings.paddle_environment},
        )
        if engine
        else None
    )
    app.state.extraction_rate_limit = RateLimit(
        settings.submission_limit, settings.submission_window_seconds
    )
    app.state.demo_rate_limit = RateLimit(
        settings.demo_submission_limit, settings.demo_submission_window_seconds
    )
    app.state.send_demo_confirmation = (
        send_demo_confirmation or HostingerSMTP(settings).send_confirmation
    )
    app.state.openrouter = openrouter or OpenRouter(settings)
    app.state.ai_record = ai_record or recorder(settings)
    if app.state.session_factory is not None:
        app.state.ai_quota = Quota(app.state.session_factory, settings)

    @app.exception_handler(RateLimited)
    def rate_limited(_request: Request, error: RateLimited) -> JSONResponse:
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
        return JSONResponse({"detail": error.detail}, status_code=429, headers=headers)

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
        account_router,
        billing_router,
        staff_router,
        jobs_router,
        applications_router,
        extraction_router,
        screening_router,
        pipeline_router,
        dashboard_router,
        demo_router,
    ):
        app.include_router(router)
    return app
