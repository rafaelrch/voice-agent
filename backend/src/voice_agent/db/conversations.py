from datetime import datetime
from decimal import Decimal
from typing import Any
import psycopg
from psycopg.types.json import Jsonb
from uuid import UUID


async def create_conversation(
    conn: psycopg.AsyncConnection, 
    room_name: str
) -> UUID:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO conversations (room_name)
            VALUES (%s)
            RETURNING id;
            """,
            (room_name,),
        )
        result = await cur.fetchone()
        return result[0]


async def add_message(
    conn: psycopg.AsyncConnection,
    conversation_id: UUID,
    role: str,
    content: str
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO messages (conversation_id, role, content)
            VALUES (%s, %s, %s);
            """,
            (conversation_id, role, content)
        )
        return None


async def finish_conversation(
    conn: psycopg.AsyncConnection,
    conversation_id: UUID,
    cost_cents: Decimal | None = None,
    metrics: dict[str, Any] | None = None,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE conversations
                set ended_at = now(),
                    duration_s = round(extract(epoch from now() - started_at))::int,
                    cost_cents = %s,
                    metrics = %s
                where id = %s;
            """,
            (
                cost_cents,
                Jsonb(metrics) if metrics is not None else None,
                conversation_id,
            ),
        )
        return None


async def fetch_messages(
    conn: psycopg.AsyncConnection,
    conversation_id: UUID
) -> list[tuple[str, str, datetime]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT role, content, created_at
                FROM messages
                WHERE conversation_id = %s
                ORDER BY created_at ASC;
            """,
            (conversation_id,),
        )

        return await cur.fetchall()


async def fetch_conversations(
    conn: psycopg.AsyncConnection,
    limit: int,
) -> list[tuple[UUID, str, datetime, datetime | None, int | None, Decimal | None, int]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT conversations.id, conversations.room_name, conversations.started_at,
                   conversations.ended_at, conversations.duration_s, conversations.cost_cents,
                   count(messages.id)
                FROM conversations
                LEFT JOIN messages
                ON messages.conversation_id = conversations.id
                GROUP BY conversations.id
                ORDER BY conversations.started_at DESC
                LIMIT %s;
            """,
            (limit,),
        )
        return await cur.fetchall()


async def fetch_conversation(
    conn: psycopg.AsyncConnection,
    conversation_id: UUID,
) -> tuple[UUID, str, datetime, datetime | None] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT id, room_name, started_at, ended_at
                FROM conversations
                WHERE id = %s;
            """,
            (conversation_id,),
        )
        return await cur.fetchone()