"""Confere, contra o banco de verdade, o repositório db/conversations.py.

Rodar a partir de backend/:
    uv run --env-file .env python scripts/check_conversations.py 2>&1 | sed -E 's#postgres(ql)?://[^ ]+#postgres://***#g'

O que ele prova, em ordem:
  1. criar a conversa devolve um UUID, e a linha nasce com room_name, com
     started_at preenchido pelo banco e com ended_at vazio;
  2. três mensagens (user, tool, assistant) voltam na mesma ordem e com o
     conteúdo igual ao gravado, acentos e JSON incluídos;
  3. um role fora da lista é recusado pelo banco (CheckViolation), e a conexão
     continua funcionando depois do erro (a decisão 4: avisa e continua);
  4. encerrar a conversa preenche ended_at, depois do started_at;
  5. apagar a conversa apaga as mensagens junto (on delete cascade): é o
     mecanismo da retenção da LGPD.

Diferente do check_reschedule, aqui NÃO usamos force_rollback: dentro de uma
transação, now() devolve sempre o horário do começo dela, as mensagens sairiam
com o mesmo created_at, e conferir a ordem não teria sentido. Por isso o script
grava de verdade e apaga tudo no fim (o cenário 5, ou o finally).
"""

import asyncio
import json
import os
import traceback
from uuid import UUID

import psycopg

from voice_agent.db.conversations import (
    add_message,
    create_conversation,
    fetch_messages,
    finish_conversation,
)

ROOM_NAME = "TESTE check_conversations"

# O que uma linha "tool" vai guardar no chat (decisão 2): nome, argumentos e
# resultado juntos, em JSON com ensure_ascii=False. Os acentos de "avaliação"
# têm que voltar do banco iguais.
TOOL_CONTENT = json.dumps(
    {
        "name": "agendar",
        "arguments": '{"service_name": "avaliação", "starts_at": "2099-01-07T15:00"}',
        "output": '{"status": "booked", "starts_at": "2099-01-07 15:00"}',
    },
    ensure_ascii=False,
)

MESSAGES = [
    ("user", "quero marcar uma avaliação"),
    ("tool", TOOL_CONTENT),
    ("assistant", "Pronto! Sua avaliação está marcada para quarta, dia 7, às 15h."),
]

DATABASE_URL = os.environ["DATABASE_URL"]

failures: list[str] = []


def check(label: str, ok: bool) -> None:
    """Imprime ✅ ou ❌ e guarda as falhas para o resumo do fim."""
    print(f"   {'✅' if ok else '❌'} {label}")
    if not ok:
        failures.append(label)


async def fetch_conversation(conn: psycopg.AsyncConnection, conversation_id: UUID):
    """(room_name, started_at, ended_at) direto da tabela, sem passar pelo repositório."""
    cur = await conn.execute(
        "select room_name, started_at, ended_at from conversations where id = %s",
        (conversation_id,),
    )
    return await cur.fetchone()


async def count_messages(conn: psycopg.AsyncConnection, conversation_id: UUID) -> int:
    cur = await conn.execute(
        "select count(*) from messages where conversation_id = %s",
        (conversation_id,),
    )
    return (await cur.fetchone())[0]


async def main() -> None:
    # autocommit=True, como no chat.py: cada INSERT é uma transação própria e
    # ganha o seu próprio now(). É também o que permite seguir depois de um erro.
    async with await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True) as conn:
        conversation_id = None
        try:
            # 1. Criar ---------------------------------------------------------
            print("\n1. criar a conversa:")
            conversation_id = await create_conversation(conn, ROOM_NAME)
            check("devolveu um UUID", isinstance(conversation_id, UUID))
            room_name, started_at, ended_at = await fetch_conversation(conn, conversation_id)
            check(f"room_name = {room_name!r}", room_name == ROOM_NAME)
            check("started_at preenchido pelo banco", started_at is not None)
            check("ended_at ainda vazio (a conversa não acabou)", ended_at is None)

            # 2. Gravar e ler as mensagens ------------------------------------
            print("\n2. gravar user, tool e assistant, e ler de volta:")
            for role, content in MESSAGES:
                await add_message(conn, conversation_id, role, content)
            rows = await fetch_messages(conn, conversation_id)
            check(f"voltaram {len(rows)} mensagens", len(rows) == len(MESSAGES))
            check(
                "na mesma ordem e com o mesmo conteúdo (acentos e JSON incluídos)",
                [(role, content) for role, content, _ in rows] == MESSAGES,
            )
            times = [created_at for _, _, created_at in rows]
            # Com autocommit, cada INSERT tem o seu now(). Se os três saírem
            # iguais, as gravações estão presas numa transação só.
            check("cada mensagem com o seu próprio created_at", len(set(times)) == len(times))

            # 3. Role inválido -------------------------------------------------
            print("\n3. role fora da lista ('system'):")
            try:
                await add_message(conn, conversation_id, "system", "isto não pode entrar")
                check("o banco recusou", False)
            except psycopg.errors.CheckViolation:
                check("o banco recusou -> CheckViolation", True)
            rows = await fetch_messages(conn, conversation_id)
            check("a conexão continua funcionando (ainda lê as 3 mensagens)", len(rows) == len(MESSAGES))

            # 4. Encerrar ------------------------------------------------------
            print("\n4. encerrar a conversa:")
            await finish_conversation(conn, conversation_id)
            _, started_at, ended_at = await fetch_conversation(conn, conversation_id)
            check("ended_at preenchido", ended_at is not None)
            check("ended_at depois do started_at", ended_at is not None and ended_at >= started_at)

            # 5. Apagar (cascade) ----------------------------------------------
            print("\n5. apagar a conversa:")
            await conn.execute("delete from conversations where id = %s", (conversation_id,))
            check("as mensagens foram junto (on delete cascade)", await count_messages(conn, conversation_id) == 0)
            conversation_id = None  # já apagada: o finally não precisa fazer nada

        except Exception as error:
            # Um erro que nenhum cenário esperava vira ❌ com o tipo, a primeira
            # linha da mensagem e a linha do repositório onde ele estourou, para
            # dar para achar o bug. A exceção é o erro de conexão
            # (OperationalError): a mensagem dele pode trazer o endereço do banco,
            # então dele só sai o tipo.
            text = type(error).__name__
            if not isinstance(error, psycopg.OperationalError):
                text += f": {(str(error).splitlines() or [''])[0]}"
                frames = [f for f in traceback.extract_tb(error.__traceback__) if f.filename.endswith("conversations.py")]
                if frames:
                    text += f" (em {frames[-1].name}, linha {frames[-1].lineno} do conversations.py)"
            check(f"erro inesperado -> {text}", False)

        finally:
            # Se algo parou o script antes do cenário 5, apaga o que ele criou.
            if conversation_id is not None:
                await conn.execute("delete from conversations where id = %s", (conversation_id,))
                print("\nlimpeza: conversa de teste apagada (com as mensagens)")

    if failures:
        print(f"\n{len(failures)} conferência(s) falharam.")
        raise SystemExit(1)
    print("\nTudo certo: os 5 cenários passaram.")


asyncio.run(main())
