import os

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from voice_agent.api.token import router as token_router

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


def create_app(allowed_origins: list[str] | None = None) -> FastAPI:
    if allowed_origins is None:
        allowed_origins = load_allowed_origins()

    app = FastAPI(title="Recepcionista por voz - API")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)
    app.include_router(token_router)
    return app
