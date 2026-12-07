from datetime import datetime
import psycopg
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
    conversation_id: UUID
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE conversations
                set ended_at = now()
                where id = %s;
            """,
            (conversation_id,),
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