"""Confere, contra o banco de verdade, o caso de uso list_available_slots.

Rodar a partir de backend/:
    uv run --env-file .env python scripts/check_slots.py

No dia 05/01/2099 (segunda) existem agendamentos de teste às 09:00 e às 14:00,
então esses dois horários não podem aparecer para "consulta".
"""

import asyncio
import os
from datetime import date, datetime

import psycopg

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.use_cases.scheduling import list_available_slots

MONDAY = date(2099, 1, 5)
SUNDAY = date(2099, 1, 4)
NOW = datetime(2099, 1, 3, 20, 0, tzinfo=CLINIC_TZ)  # "agora" = antes dos dois dias, nada passou

# (descrição, serviço, dia)
CASES = [
    ("consulta, segunda", "consulta", MONDAY),
    ("avaliação (40 min), segunda", "avaliação", MONDAY),
    ("consulta, domingo", "consulta", SUNDAY),
    ("serviço inexistente", "massagem", MONDAY),
]


async def main() -> None:
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as conn:
        for description, service_name, day in CASES:
            print(f"\n{description}:")
            try:
                slots = await list_available_slots(
                    conn=conn,
                    service_name=service_name,
                    day=day,
                    now=NOW,
                    tz=CLINIC_TZ,
                )
            except ValueError as error:
                # O caso de uso levanta ValueError quando o serviço não existe.
                print(f"  erro: {error}")
                continue

            print(f"  {len(slots)} horários: {' '.join(slot.strftime('%H:%M') for slot in slots)}")


asyncio.run(main())
