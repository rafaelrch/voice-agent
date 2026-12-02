import asyncio
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg

from voice_agent.db.appointments import fetch_booked_intervals

async def main() -> None:
    tz = ZoneInfo("America/Sao_Paulo")
    start = datetime(2099, 1, 5, tzinfo=tz)       # meia-noite do dia 05, em Brasília
    end = start + timedelta(days=1)               # meia-noite do dia 06

    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as conn:
        booked = await fetch_booked_intervals(conn, start, end)

    for starts_at, ends_at in booked:
        print(starts_at.astimezone(tz), "→", ends_at.astimezone(tz))


asyncio.run(main())
