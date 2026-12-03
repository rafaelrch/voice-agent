"""Confere, contra o banco de verdade, o caso de uso book_appointment.

Rodar a partir de backend/:
    uv run --env-file .env python scripts/check_book.py

O que ele prova, em ordem:
  1. caminho feliz: agenda e recebe um UUID;
  2. as recusas do passo 3 (horário repetido, madrugada);
  3. as recusas antes do banco (telefone inválido, serviço inexistente);
  4. a corrida: dois pacientes no mesmo horário AO MESMO TEMPO. Os dois passam
     na conferência do passo 3, mas só um consegue gravar; o outro esbarra na
     constraint do banco (SQLSTATE 23P01) e recebe SlotUnavailable.

Tudo o que o script cria é apagado no fim (bloco finally), então ele pode
rodar quantas vezes quiser, sempre com o mesmo resultado.
"""

import asyncio
import os
from datetime import datetime
from uuid import UUID

import psycopg

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.domain.errors import ServiceNotFound, SlotUnavailable
from voice_agent.use_cases.scheduling import book_appointment

# --- Cenário ------------------------------------------------------------------
# Segunda, 05/01/2099. Já existem agendamentos de teste às 09:00 e às 14:00.
# "Agora" é o sábado antes, à noite: nada do dia 05 passou ainda.

NOW = datetime(2099, 1, 3, 20, 0, tzinfo=CLINIC_TZ)
HAPPY_SLOT = datetime(2099, 1, 5, 10, 0, tzinfo=CLINIC_TZ)
RACE_SLOT = datetime(2099, 1, 5, 11, 0, tzinfo=CLINIC_TZ)
NIGHT_SLOT = datetime(2099, 1, 5, 3, 0, tzinfo=CLINIC_TZ)

PATIENT = "TESTE check_book"
PHONE = "(11) 98765-4321"

# autocommit=True: sem isso, o psycopg abre uma transação "escondida" no
# primeiro SELECT, e o `async with conn.transaction()` do book_appointment
# vira um SAVEPOINT dentro dela, em vez de um COMMIT de verdade. Com
# autocommit, cada `conn.transaction()` é uma transação completa.
DATABASE_URL = os.environ["DATABASE_URL"]


async def connect() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)


async def book(conn: psycopg.AsyncConnection, starts_at: datetime, **overrides) -> UUID:
    """Atalho: chama book_appointment só mudando o que o caso quer mudar."""
    args = {
        "service_name": "consulta",
        "starts_at": starts_at,
        "patient_name": PATIENT,
        "patient_phone": PHONE,
        "now": NOW,
        "tz": CLINIC_TZ,
    }
    args.update(overrides)
    return await book_appointment(conn=conn, **args)


def describe(error: Exception) -> str:
    """Mostra o tipo do erro, a mensagem e, se houver, a causa (o `from`)."""
    text = f"{type(error).__name__}: {error}"
    if error.__cause__ is not None:
        # __cause__ é exatamente o erro que veio no `raise ... from error`.
        text += f"\n      causa: {type(error.__cause__).__name__} (SQLSTATE {error.__cause__.sqlstate})"
    return text


async def main() -> None:
    created: list[UUID] = []  # tudo o que gravarmos, para apagar no fim

    conn = await connect()
    try:
        # 1. Caminho feliz -----------------------------------------------------
        print("\n1. consulta segunda às 10:00 (livre):")
        appointment_id = await book(conn, HAPPY_SLOT)
        created.append(appointment_id)
        print(f"   ✅ gravado, id = {appointment_id}")

        # 2 a 5. Recusas esperadas -------------------------------------------
        # (descrição, horário, o que muda, erro esperado)
        refusals = [
            ("o mesmo horário das 10:00 de novo", HAPPY_SLOT, {}, SlotUnavailable),
            ("segunda às 03:00 (madrugada)", NIGHT_SLOT, {}, SlotUnavailable),
            ("telefone sem DDD", HAPPY_SLOT, {"patient_phone": "98765-4321"}, ValueError),
            ("serviço 'massagem'", HAPPY_SLOT, {"service_name": "massagem"}, ServiceNotFound),
        ]
        for number, (description, starts_at, overrides, expected) in enumerate(refusals, start=2):
            print(f"\n{number}. {description}:")
            try:
                unexpected_id = await book(conn, starts_at, **overrides)
                created.append(unexpected_id)
                print(f"   ❌ GRAVOU (não devia!), id = {unexpected_id}")
            except expected as error:
                print(f"   ✅ recusado -> {describe(error)}")

        # 6. A corrida ---------------------------------------------------------
        # Duas conexões = dois "pacientes" diferentes. O asyncio.gather dispara
        # os dois ao mesmo tempo; return_exceptions=True faz o gather devolver
        # o erro como resultado, em vez de explodir no primeiro.
        print("\n6. corrida: dois pacientes pedem segunda às 11:00 ao mesmo tempo:")
        conn_a, conn_b = await connect(), await connect()
        try:
            results = await asyncio.gather(
                book(conn_a, RACE_SLOT, patient_name=f"{PATIENT} A"),
                book(conn_b, RACE_SLOT, patient_name=f"{PATIENT} B"),
                return_exceptions=True,
            )
        finally:
            await conn_a.close()
            await conn_b.close()

        for patient, result in zip("AB", results):
            if isinstance(result, UUID):
                created.append(result)
                print(f"   paciente {patient}: ✅ gravado, id = {result}")
            else:
                print(f"   paciente {patient}: recusado -> {describe(result)}")
        # Se a recusa veio SEM causa, o paciente B chegou atrasado e foi barrado
        # já no passo 3 (a corrida "não aconteceu" dessa vez). Com causa
        # ExclusionViolation (23P01), foi o banco quem decidiu: a corrida real.

    finally:
        # Limpeza: apaga só o que este script criou, mesmo se algo deu errado.
        if created:
            await conn.execute("delete from appointments where id = any(%s)", (created,))
            print(f"\nlimpeza: {len(created)} agendamento(s) de teste apagado(s)")
        await conn.close()


asyncio.run(main())
