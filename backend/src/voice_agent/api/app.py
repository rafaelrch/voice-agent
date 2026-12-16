import logging
import os

import psycopg
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from voice_agent.api.admin import router as admin_router
from voice_agent.api.rate_limit import SlidingWindowLimiter
from voice_agent.api.token import (
    GLOBAL_LIMIT,
    GLOBAL_WINDOW_SECONDS,
    IP_LIMIT,
    IP_WINDOW_SECONDS,
)
from voice_agent.api.token import router as token_router

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


def load_allowed_origins() -> list[str]:
    raw = os.environ.get("ALLOWED_ORIGINS", "")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    if not origins:
        raise RuntimeError("ALLOWED_ORIGINS vazio: defina no backend/.env (ex.: http://localhost:3000)")
    if "*" in origins:
        raise RuntimeError("ALLOWED_ORIGINS não aceita '*': liste as origens uma a uma")
    return origins


async def database_error(request: Request, error: Exception) -> JSONResponse:
    logger.warning("erro no banco: %s", type(error).__name__)
    return JSONResponse(status_code=503, content={"detail": "banco indisponível"})


def create_app(
    allowed_origins: list[str] | None = None,
    ip_limiter: SlidingWindowLimiter | None = None,
    global_limiter: SlidingWindowLimiter | None = None,
) -> FastAPI:
    if allowed_origins is None:
        allowed_origins = load_allowed_origins()
    if ip_limiter is None:
        ip_limiter = SlidingWindowLimiter(limit=IP_LIMIT, window_seconds=IP_WINDOW_SECONDS)
    if global_limiter is None:
        global_limiter = SlidingWindowLimiter(limit=GLOBAL_LIMIT, window_seconds=GLOBAL_WINDOW_SECONDS)

    app = FastAPI(title="Recepcionista por voz - API")
    app.state.ip_limiter = ip_limiter
    app.state.global_limiter = global_limiter
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Admin-Key"],
    )
    app.add_exception_handler(psycopg.Error, database_error)
    app.include_router(router)
    app.include_router(token_router)
    app.include_router(admin_router)
    return app
