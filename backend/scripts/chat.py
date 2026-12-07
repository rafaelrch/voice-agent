from datetime import datetime
from voice_agent.agent.loop import run_turn, FALLBACK_REPLY
from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.db.conversations import create_conversation, add_message, finish_conversation
from openai import APIError, AsyncOpenAI
import psycopg
import asyncio
import os
import json

OPENAI_MODEL = os.environ["OPENAI_MODEL"]
DATABASE_URL = os.environ["DATABASE_URL"]

async def main() -> None:
    client = AsyncOpenAI()

    async with await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True) as conn:

        try:
            conversation_id = await create_conversation(conn, "terminal")
        except psycopg.Error as error:
            print("Erro ao iniciar conversa", type(error).__name__)
            return error

        history = []

        print("Digite sair (ou Enter vazio) para encerrar.")
        try:
            while True:        
                fala = input("Paciente: ").strip()
                if not fala or fala.lower() == "sair":
                    break
                history.append({"role": "user", "content": fala})

                await _save(add_message(conn, conversation_id, "user", fala))
                
                now = datetime.now(CLINIC_TZ)
                try:
                    tool_log = []
                    resposta = await run_turn(client, conn, OPENAI_MODEL, history, now, tool_log)
                except APIError as error:
                    print("[erro da OpenAI]", type(error).__name__)
                    resposta = FALLBACK_REPLY

                for item in tool_log:
                    await _save(add_message(conn, conversation_id, "tool", json.dumps(item, ensure_ascii=False)))
                await _save(add_message(conn, conversation_id, "assistant", resposta))
                
                print("Recepcionista:", resposta)

        finally:
            await _save(finish_conversation(conn, conversation_id))


async def _save(func):
    try:
        result = await func
    except psycopg.Error as error:
        print("[aviso] não gravei", type(error).__name__)
    

asyncio.run(main())