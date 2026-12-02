"""Confere, contra o banco de verdade, o que fetch_service_by_name devolve.

Rodar a partir de backend/:
    uv run --env-file .env python scripts/check_service.py
"""

import asyncio
import os

import psycopg

from voice_agent.db.services import fetch_service_by_name

# Um caso que existe, um que não existe e um com maiúscula (o problema que vamos tratar depois).
NAMES = ["avaliação", "massagem", "Avaliação"]


async def main() -> None:
    # Uma conexão só, reaproveitada pelas três consultas.
    async with await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"]) as conn:
        for name in NAMES:
            service = await fetch_service_by_name(conn, name)
            print(f"{name!r:13} → {service!r}")

            if service is not None:
                # Desempacota a tupla na mesma ordem do select.
                service_id, service_name, duration_min = service
                print(f"{'':13}   id={service_id}  nome={service_name}  duração={duration_min} min")


asyncio.run(main())
