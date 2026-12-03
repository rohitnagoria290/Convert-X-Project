"""ConvertX API application factory."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image

from app import __version__
from app.api.router import api_router
from app.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.security import BodySizeLimitMiddleware, RateLimiter, SecurityHeadersMiddleware
from app.services.conversion_service import ConversionService
from app.services.job_store import JobStore

logger = logging.getLogger("convertx")
CLEANUP_INTERVAL_SECONDS = 30


async def _cleanup_loop(store: JobStore) -> None:
    while True:
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)
        try:
            await asyncio.to_thread(store.purge_expired)
        except Exception as exc:  # never let the janitor die
            logger.error("Cleanup failed with %s", type(exc).__name__)


def _setup_ai(app: FastAPI, settings: Settings, store: JobStore, runtime) -> None:
    from app.ai import actions as act
    from app.ai.config import get_ai_settings
    from app.ai.runtime import AIRuntime
    from app.ai.share import ShareStore
    from app.ai.workflow import WorkflowManager

    runtime = runtime or AIRuntime.create(get_ai_settings())
    app.state.ai = runtime
    app.state.workflows = WorkflowManager(app.state.conversions, store, act.Env(settings=settings, runtime=runtime))
    app.state.shares = ShareStore(settings.temp_dir, runtime.settings.max_share_minutes)


def create_app(settings: Settings | None = None, ai_runtime=None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = JobStore(settings.temp_dir, settings.result_ttl_seconds)
        app.state.settings = settings
        app.state.store = store
        app.state.conversions = ConversionService(settings, store)
        app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
        _setup_ai(app, settings, store, ai_runtime)
        Image.MAX_IMAGE_PIXELS = settings.max_image_pixels  # Pillow's own bomb guard, as a second layer
        janitor = asyncio.create_task(_cleanup_loop(store))
        try:
            yield
        finally:
            janitor.cancel()
            with suppress(asyncio.CancelledError):
                await janitor
            if getattr(app.state, "shares", None):
                app.state.shares.purge_all()
            store.purge_all()

    app = FastAPI(
        title="ConvertX API",
        version=__version__,
        description="Privacy-first file conversion. Files are processed temporarily and deleted after "
                    "download or expiry.",
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )
    register_exception_handlers(app)

    # Added innermost-first: CORS ends up outermost so even rejected uploads carry CORS headers.
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Session-Token"],
        expose_headers=["Content-Disposition"],
    )

    app.include_router(api_router, prefix="/api")
    return app


app = create_app()
