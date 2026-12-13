import os
import secrets
from collections.abc import AsyncIterator
from datetime import date, datetime, time, timedelta
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

from voice_agent.db.appointments import fetch_appointments_between
from voice_agent.db.conversations import fetch_conversation, fetch_conversations, fetch_messages
from voice_agent.domain.business_hours import CLINIC_TZ

ADMIN_KEY_HEADER = "X-Admin-Key"
MIN_ADMIN_KEY_LENGTH = 32

admin_key_header = APIKeyHeader(name=ADMIN_KEY_HEADER, auto_error=False)


def require_admin_key(provided: Annotated[str | None, Depends(admin_key_header)]) -> None:
    expected = os.environ.get("ADMIN_API_KEY", "")
    if len(expected) < MIN_ADMIN_KEY_LENGTH:
        raise HTTPException(
            status_code=503,
            detail="leitura desligada: ADMIN_API_KEY não configurada",
        )
    if provided is None or not secrets.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(
            status_code=401,
            detail="chave de admin ausente ou errada",
            headers={"WWW-Authenticate": "APIKey"},
        )


async def get_conn() -> AsyncIterator[psycopg.AsyncConnection]:
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as conn:
        await conn.set_read_only(True)
        yield conn


Conn = Annotated[psycopg.AsyncConnection, Depends(get_conn)]

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin_key)])


class Appointment(BaseModel):
    id: UUID
    patient_name: str
    patient_phone: str
    service: str
    starts_at: datetime
    ends_at: datetime
    status: str


class DayAgenda(BaseModel):
    day: date
    appointments: list[Appointment]


class ConversationSummary(BaseModel):
    id: UUID
    room_name: str
    started_at: datetime
    ended_at: datetime | None
    duration_s: int | None
    cost_cents: float | None
    message_count: int


class ConversationList(BaseModel):
    conversations: list[ConversationSummary]


class Message(BaseModel):
    role: str
    content: str
    created_at: datetime


class Transcript(BaseModel):
    id: UUID
    room_name: str
    started_at: datetime
    ended_at: datetime | None
    messages: list[Message]


def clinic_time(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment.astimezone(CLINIC_TZ)


@router.get("/appointments", response_model=DayAgenda)
async def day_agenda(conn: Conn, day: date | None = None) -> DayAgenda:
    if day is None:
        day = datetime.now(CLINIC_TZ).date()
    day_start = datetime.combine(day, time.min, tzinfo=CLINIC_TZ)
    day_end = day_start + timedelta(days=1)

    rows = await fetch_appointments_between(conn, day_start, day_end)
    appointments = [
        Appointment(
            id=appointment_id,
            patient_name=patient_name,
            patient_phone=patient_phone,
            service=service,
            starts_at=clinic_time(starts_at),
            ends_at=clinic_time(ends_at),
            status=status,
        )
        for appointment_id, patient_name, patient_phone, service, starts_at, ends_at, status in rows
    ]
    return DayAgenda(day=day, appointments=appointments)


@router.get("/conversations", response_model=ConversationList)
async def list_conversations(
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ConversationList:
    rows = await fetch_conversations(conn, limit)
    conversations = [
        ConversationSummary(
            id=conversation_id,
            room_name=room_name,
            started_at=clinic_time(started_at),
            ended_at=clinic_time(ended_at),
            duration_s=duration_s,
            cost_cents=float(cost_cents) if cost_cents is not None else None,
            message_count=message_count,
        )
        for conversation_id, room_name, started_at, ended_at, duration_s, cost_cents, message_count in rows
    ]
    return ConversationList(conversations=conversations)


@router.get("/conversations/{conversation_id}", response_model=Transcript)
async def conversation_transcript(conversation_id: UUID, conn: Conn) -> Transcript:
    conversation = await fetch_conversation(conn, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")

    _, room_name, started_at, ended_at = conversation
    rows = await fetch_messages(conn, conversation_id)
    messages = [
        Message(role=role, content=content, created_at=clinic_time(created_at))
        for role, content, created_at in rows
    ]
    return Transcript(
        id=conversation_id,
        room_name=room_name,
        started_at=clinic_time(started_at),
        ended_at=clinic_time(ended_at),
        messages=messages,
    )
