"""Confere, contra o banco de verdade, o ciclo buscar + cancelar.

Rodar a partir de backend/:
    uv run --env-file .env python scripts/check_cancel.py

O que ele prova, em ordem:
  1. agenda uma consulta (ponto de partida);
  2. find_appointments acha o agendamento mesmo com o telefone em outro formato;
  3. outro telefone não vê nada;
  4. cancelar com o telefone ERRADO não cancela (e o agendamento continua lá);
  5. cancelar um id que não existe dá exatamente o MESMO erro do item 4;
  6. cancelar com o telefone certo funciona e o agendamento some da busca;
  7. cancelar de novo dá erro (já não está 'booked');
  8. o horário cancelado ficou livre: dá para agendar nele de novo;
  9. não dá para cancelar o que já aconteceu.

Tudo o que o script cria é apagado no fim (bloco finally).
"""

import asyncio
import os
from datetime import datetime
from uuid import UUID, uuid4

import psycopg

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.domain.errors import AppointmentNotFound
from voice_agent.use_cases.scheduling import (
    book_appointment,
    cancel_appointment,
    find_appointments,
)

# --- Cenário ------------------------------------------------------------------
# Segunda, 05/01/2099, às 10:00. "Agora" é o sábado antes, à noite.
# Os telefones abaixo não são usados por nenhuma outra linha do banco, então
# as buscas só enxergam o que este script criar.

NOW = datetime(2099, 1, 3, 20, 0, tzinfo=CLINIC_TZ)
AFTER_THE_APPOINTMENT = datetime(2099, 1, 6, 8, 0, tzinfo=CLINIC_TZ)  # terça: a consulta já passou
SLOT = datetime(2099, 1, 5, 10, 0, tzinfo=CLINIC_TZ)

OWNER_PHONE = "(19) 90000-1234"
SAME_PHONE_OTHER_FORMAT = "+55 19 90000 1234"
STRANGER_PHONE = "(21) 99999-8888"

# Mesmo motivo do check_book: com autocommit, cada `conn.transaction()` dos
# casos de uso é uma transação completa, e não um savepoint.
DATABASE_URL = os.environ["DATABASE_URL"]


def show(appointments: list[tuple[UUID, str, datetime]]) -> str:
    """Formata a lista do find_appointments: 'consulta 05/01 10:00' ou '(nenhum)'."""
    if not appointments:
        return "(nenhum)"
    return ", ".join(
        f"{service} {starts_at.astimezone(CLINIC_TZ):%d/%m %H:%M}"
        for _id, service, starts_at in appointments
    )


async def expect_not_found(description: str, coro) -> None:
    """Roda um cancelamento que DEVE falhar e mostra a mensagem do erro."""
    try:
        await coro
        print(f"   ❌ {description}: cancelou (não devia!)")
    except AppointmentNotFound as error:
        print(f"   ✅ {description}: recusado -> {error}")


async def main() -> None:
    created: list[UUID] = []

    conn = await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)
    try:
        # 1. Ponto de partida -------------------------------------------------
        print("\n1. agenda consulta segunda às 10:00:")
        appointment_id = await book_appointment(
            conn=conn,
            service_name="consulta",
            starts_at=SLOT,
            patient_name="TESTE check_cancel",
            patient_phone=OWNER_PHONE,
            now=NOW,
            tz=CLINIC_TZ,
        )
        created.append(appointment_id)
        print(f"   ✅ gravado, id = {appointment_id}")

        # 2 e 3. Buscar --------------------------------------------------------
        print("\n2. busca com o mesmo telefone, em outro formato:")
        found = await find_appointments(conn, SAME_PHONE_OTHER_FORMAT, NOW)
        print(f"   {'✅' if len(found) == 1 else '❌'} {show(found)}")

        print("\n3. busca com o telefone de outra pessoa:")
        found = await find_appointments(conn, STRANGER_PHONE, NOW)
        print(f"   {'✅' if not found else '❌'} {show(found)}")

        # 4 e 5. Tentativas que não podem cancelar ----------------------------
        # Repare que as DUAS mensagens são iguais: quem tenta não descobre se o
        # id existe (proteção contra enumeração).
        print("\n4 e 5. tentativas indevidas:")
        await expect_not_found(
            "telefone errado", cancel_appointment(conn, appointment_id, STRANGER_PHONE, NOW)
        )
        await expect_not_found(
            "id inexistente", cancel_appointment(conn, uuid4(), OWNER_PHONE, NOW)
        )
        found = await find_appointments(conn, OWNER_PHONE, NOW)
        print(f"   {'✅' if len(found) == 1 else '❌'} o agendamento continua lá: {show(found)}")

        # 6 e 7. Cancelar de verdade ------------------------------------------
        print("\n6. cancela com o telefone certo:")
        await cancel_appointment(conn, appointment_id, OWNER_PHONE, NOW)
        found = await find_appointments(conn, OWNER_PHONE, NOW)
        print(f"   {'✅' if not found else '❌'} cancelado; a busca agora mostra: {show(found)}")

        print("\n7. cancela o mesmo de novo:")
        await expect_not_found(
            "já cancelado", cancel_appointment(conn, appointment_id, OWNER_PHONE, NOW)
        )

        # 8. O horário voltou a ficar livre -------------------------------------
        # A constraint de sobreposição só olha linhas 'booked'. Como a linha
        # cancelada continua no banco (soft delete), este INSERT só funciona
        # porque o status mudou.
        print("\n8. agenda de novo no horário que foi cancelado:")
        second_id = await book_appointment(
            conn=conn,
            service_name="consulta",
            starts_at=SLOT,
            patient_name="TESTE check_cancel 2",
            patient_phone=OWNER_PHONE,
            now=NOW,
            tz=CLINIC_TZ,
        )
        created.append(second_id)
        print(f"   ✅ gravado de novo, id = {second_id}")

        # 9. O passado não se cancela -------------------------------------------
        print("\n9. tenta cancelar depois que a consulta já aconteceu:")
        await expect_not_found(
            "já passou",
            cancel_appointment(conn, second_id, OWNER_PHONE, AFTER_THE_APPOINTMENT),
        )

    finally:
        # Limpeza: apaga as linhas criadas, inclusive a cancelada. Aqui é um
        # DELETE de verdade porque são dados de teste, não histórico da clínica.
        if created:
            await conn.execute("delete from appointments where id = any(%s)", (created,))
            print(f"\nlimpeza: {len(created)} agendamento(s) de teste apagado(s)")
        await conn.close()


asyncio.run(main())
