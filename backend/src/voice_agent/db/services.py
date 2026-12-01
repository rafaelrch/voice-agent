import psycopg
from uuid import UUID


async def fetch_service_by_name(
    conn: psycopg.AsyncConnection, 
    service: str, 
) -> tuple[UUID, str, int] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            select id, name, duration_min
                from services
                where name = %s and active = true;
            """,
            (service,),
        )
        return await cur.fetchone()