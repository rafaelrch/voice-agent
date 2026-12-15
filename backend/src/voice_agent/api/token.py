import os
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from livekit import api
from pydantic import BaseModel, ConfigDict

from voice_agent.api.rate_limit import SlidingWindowLimiter

AGENT_NAME = "receptionist"
TOKEN_TTL = timedelta(minutes=5)
IP_LIMIT = 10
IP_WINDOW_SECONDS = 600
GLOBAL_LIMIT = 60
GLOBAL_WINDOW_SECONDS = 3600
GLOBAL_KEY = "global"
UNKNOWN_CLIENT = "unknown"

router = APIRouter()


async def limit_token_requests(request: Request) -> None:
    ip = request.client.host if request.client is not None else UNKNOWN_CLIENT
    ip_limiter: SlidingWindowLimiter = request.app.state.ip_limiter
    global_limiter: SlidingWindowLimiter = request.app.state.global_limiter

    wait = max(ip_limiter.retry_after(ip), global_limiter.retry_after(GLOBAL_KEY))
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail="muitas tentativas: aguarde um pouco e tente de novo",
            headers={"Retry-After": str(wait)},
        )

    ip_limiter.record(ip)
    global_limiter.record(GLOBAL_KEY)


def new_room_name() -> str:
    return f"consulta-{secrets.token_hex(6)}"


def new_participant_identity() -> str:
    return f"paciente-{secrets.token_hex(6)}"


def build_participant_token(api_key: str, api_secret: str, room_name: str, identity: str) -> str:
    grants = api.VideoGrants(
        room_join=True,
        room=room_name,
        can_subscribe=True,
        can_publish=True,
        can_publish_sources=["microphone"],
    )
    room_config = api.RoomConfiguration(
        agents=[api.RoomAgentDispatch(agent_name=AGENT_NAME)],
    )
    return (
        api.AccessToken(api_key=api_key, api_secret=api_secret)
        .with_identity(identity=identity)
        .with_grants(grants=grants)
        .with_ttl(ttl=TOKEN_TTL)
        .with_room_config(config=room_config)
        .to_jwt()
    )


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TokenResponse(BaseModel):
    server_url: str
    participant_token: str


@router.post(
    "/token",
    status_code=201,
    response_model=TokenResponse,
    dependencies=[Depends(limit_token_requests)],
)
async def create_token(body: TokenRequest | None = None) -> TokenResponse:
    room_name = new_room_name()
    identity = new_participant_identity()

    livekit_url = os.environ["LIVEKIT_URL"]
    livekit_api_key = os.environ["LIVEKIT_API_KEY"]
    livekit_api_secret = os.environ["LIVEKIT_API_SECRET"]

    participant_token = build_participant_token(
        api_key=livekit_api_key,
        api_secret=livekit_api_secret,
        room_name=room_name,
        identity=identity,
    )
    return TokenResponse(server_url=livekit_url, participant_token=participant_token)
