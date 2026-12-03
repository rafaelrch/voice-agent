from datetime import datetime
import psycopg
from uuid import UUID

async def fetch_booked_intervals(
    conn: psycopg.AsyncConnection, day_start: datetime, day_end: datetime
) -> list[tuple[datetime, datetime]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            select starts_at, ends_at
                from appointments
                where status = 'booked' and starts_at >= %s and starts_at < %s
                order by starts_at ASC;
            """,
            (day_start, day_end),
        )
        return await cur.fetchall()

async def insert_appointment(
        conn: psycopg.AsyncConnection,
        patient_name: str,
        patient_phone: str,
        service_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
) -> UUID:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id;
            """,
            
            (patient_name, patient_phone, service_id, starts_at, ends_at),
        )
        result = await cur.fetchone()
        return result[0]