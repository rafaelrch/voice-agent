from datetime import datetime
from voice_agent.agent.loop import run_turn, FALLBACK_REPLY
from voice_agent.domain.business_hours import CLINIC_TZ
from openai import APIError, AsyncOpenAI
import psycopg
import asyncio
import os

OPENAI_MODEL = os.environ["OPENAI_MODEL"]
DATABASE_URL = os.environ["DATABASE_URL"]

async def main() -> None:
    client = AsyncOpenAI()

    async with await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True) as conn:
        history = []

        print("Digite sair (ou Enter vazio) para encerrar.")
        while True:        
            fala = input("Paciente: ").strip()
            if not fala or fala.lower() == "sair":
                break
            history.append({"role": "user", "content": fala})
            now = datetime.now(CLINIC_TZ)
            try:
                resposta = await run_turn(client, conn, OPENAI_MODEL, history, now)
            except APIError as error:
                print("[erro da OpenAI]", type(error).__name__)
                print("Recepcionista:", FALLBACK_REPLY)
                continue

            print("Recepcionista:", resposta)
    

asyncio.run(main())