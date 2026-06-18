"""
ATVDS FastAPI application entry point.

Mounts all routers, CORS, rate-limiting middleware, Prometheus metrics,
and WebSocket endpoints.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("atvds.startup", env=settings.app_env)
    # Ensure MinIO buckets exist
    try:
        from app.storage.minio_client import minio_client
        for bucket in [
            settings.minio_bucket_frames,
            settings.minio_bucket_annotated,
            settings.minio_bucket_xai,
        ]:
            minio_client.ensure_bucket(bucket)
    except Exception as exc:
        logger.warning("startup.minio_init_failed", exc=str(exc))
    yield
    logger.info("atvds.shutdown")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="ATVDS — Automated Traffic Violation Detection System",
    description=(
        "AI-powered computer vision platform that automatically processes "
        "traffic surveillance images to detect, classify, and document violations."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Rate limiting middleware (Redis sliding window)
# ---------------------------------------------------------------------------


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    """100 req/min per API key. Requirements: 23.5"""
    # Skip rate limiting for non-API paths
    if not request.url.path.startswith("/api/"):
        return await call_next(request)

    api_key = request.headers.get("X-API-Key")
    if not api_key:
        return await call_next(request)

    try:
        import time
        import redis as redis_lib
        r = redis_lib.from_url(settings.redis_url, decode_responses=True)
        window = int(time.time() // 60)
        rl_key = f"rl:{api_key}:{window}"
        count = r.incr(rl_key)
        r.expire(rl_key, 120)
        if count > settings.rate_limit_per_minute:
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Rate limit exceeded"},
                headers={"Retry-After": "60"},
            )
    except Exception:
        pass  # Redis unavailable — fail open

    return await call_next(request)


# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------

try:
    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app, endpoint="/metrics")
except ImportError:
    pass

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

from app.api.routers.auth import router as auth_router
from app.api.routers.violations import router as violations_router
from app.api.routers.frames import router as frames_router
from app.api.routers.analytics import router as analytics_router
from app.api.routers.config import router as config_router
from app.api.routers.users import router as users_router
from app.api.routers.websockets import router as ws_router
from app.api.routers.ingest import router as ingest_router

_PREFIX = settings.api_v1_prefix

app.include_router(auth_router, prefix=_PREFIX)
app.include_router(violations_router, prefix=_PREFIX)
app.include_router(frames_router, prefix=_PREFIX)
app.include_router(analytics_router, prefix=_PREFIX)
app.include_router(config_router, prefix=_PREFIX)
app.include_router(users_router, prefix=_PREFIX)
app.include_router(ingest_router, prefix=_PREFIX)
app.include_router(ws_router)  # WebSocket routes — no version prefix


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok", "version": "0.1.0"}
