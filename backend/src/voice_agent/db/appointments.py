from datetime import datetime
import psycopg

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