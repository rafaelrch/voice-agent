"""Confere, contra o banco de verdade, o caso de uso reschedule_appointment.

Rodar a partir de backend/:
    uv run --env-file .env python scripts/check_reschedule.py 2>&1 | sed -E 's#postgres(ql)?://[^ ]+#postgres://***#g'

O que ele prova, em ordem (os 5 cenários do ADR #5):
  1. caminho feliz: consulta das 13:00 para as 14:00;
  2. horários encostados: consulta das 13:00 para as 13:30;
  3. horário novo ocupado: SlotUnavailable, e o antigo continua marcado;
  4. telefone errado: AppointmentNotFound, e o antigo continua marcado;
  5. sobreposição com o próprio horário: avaliação (40 min) das 15:00 para as
     15:30. Só funciona porque o caso de uso CANCELA ANTES de agendar.

Nada é gravado de verdade: cada cenário roda dentro de
conn.transaction(force_rollback=True), que desfaz tudo no fim. Lá dentro, o
conn.transaction() do caso de uso vira um SAVEPOINT. Se ele falhar, voltar ao
savepoint desfaz o cancelamento do mesmo jeito que um ROLLBACK desfaria. Por
isso o script pode rodar quantas vezes quiser, sempre com o mesmo resultado.
"""

import asyncio
import os
from datetime import datetime, timedelta
from uuid import UUID

import psycopg

from voice_agent.domain.business_hours import CLINIC_TZ
from voice_agent.domain.errors import AppointmentNotFound, SlotUnavailable
from voice_agent.use_cases.scheduling import book_appointment, reschedule_appointment

# --- Cenário ------------------------------------------------------------------
# Quarta, 07/01/2099, à tarde. "Agora" é o sábado antes, à noite, como nos
# outros check_*: nada do dia 07 passou ainda. A segunda 05/01/2099 já tem
# agendamentos de teste fixos (ver check_book.py), por isso este usa outro dia.

NOW = datetime(2099, 1, 3, 20, 0, tzinfo=CLINIC_TZ)
DAY = datetime(2099, 1, 7, tzinfo=CLINIC_TZ)  # meia-noite do dia do cenário

PATIENT = "TESTE check_reschedule"
PHONE = "11977770001"
# Um segundo paciente: quem "ocupa" um horário no cenário 3 e o telefone
# errado do cenário 4.
OTHER_PATIENT = "TESTE check_reschedule outro"
OTHER_PHONE = "11977770002"

DATABASE_URL = os.environ["DATABASE_URL"]

failures: list[str] = []  # cada conferência que der ❌ entra aqui


def at(hour: int, minute: int = 0) -> datetime:
    """Um horário do dia do cenário, no fuso da clínica."""
    return DAY.replace(hour=hour, minute=minute)


def check(label: str, ok: bool) -> None:
    """Imprime ✅ ou ❌ e guarda as falhas para o resumo do fim."""
    print(f"   {'✅' if ok else '❌'} {label}")
    if not ok:
        failures.append(label)


# --- Atalhos para os casos de uso ---------------------------------------------

async def book(
    conn: psycopg.AsyncConnection,
    starts_at: datetime,
    service_name: str = "consulta",
    name: str = PATIENT,
    phone: str = PHONE,
) -> UUID:
    return await book_appointment(
        conn=conn,
        service_name=service_name,
        starts_at=starts_at,
        patient_name=name,
        patient_phone=phone,
        now=NOW,
        tz=CLINIC_TZ,
    )


async def reschedule(
    conn: psycopg.AsyncConnection,
    appointment_id: UUID,
    new_starts_at: datetime,
    phone: str = PHONE,
) -> UUID:
    return await reschedule_appointment(
        conn=conn,
        appointment_id=appointment_id,
        patient_phone=phone,
        new_starts_at=new_starts_at,
        now=NOW,
        tz=CLINIC_TZ,
    )


# --- Leituras para conferir o estado do banco ---------------------------------
# Lemos direto com SQL, sem passar pelos casos de uso: o objetivo é conferir
# o que de fato ficou na tabela, não o que o código acha que fez.

async def fetch(conn: psycopg.AsyncConnection, appointment_id: UUID) -> tuple[str, str, datetime, str]:
    """(nome, serviço, início, status) de um agendamento."""
    cur = await conn.execute(
        """
        select a.patient_name, s.name, a.starts_at, a.status
          from appointments a
          join services s on s.id = a.service_id
         where a.id = %s
        """,
        (appointment_id,),
    )
    return await cur.fetchone()


async def status_of(conn: psycopg.AsyncConnection, appointment_id: UUID) -> str:
    return (await fetch(conn, appointment_id))[3]


async def count_booked(conn: psycopg.AsyncConnection, phone: str | None = None) -> int:
    """Quantos 'booked' existem no dia do cenário (de um telefone, ou de todos)."""
    sql = "select count(*) from appointments where status = 'booked' and starts_at >= %s and starts_at < %s"
    params: list = [DAY, DAY + timedelta(days=1)]
    if phone is not None:
        sql += " and patient_phone = %s"
        params.append(phone)
    cur = await conn.execute(sql, params)
    return (await cur.fetchone())[0]


# --- Os 5 cenários ------------------------------------------------------------

async def scenario_happy_path(conn: psycopg.AsyncConnection) -> None:
    old_id = await book(conn, at(13))
    new_id = await reschedule(conn, old_id, at(14))

    check("devolveu um id novo (não o antigo)", new_id != old_id)
    check("o antigo ficou 'canceled'", await status_of(conn, old_id) == "canceled")
    name, service, starts_at, status = await fetch(conn, new_id)
    # starts_at vem do banco em UTC; a comparação de datetimes com fuso
    # compara o INSTANTE, então 17:00 UTC == 14:00 em São Paulo.
    check("o novo está 'booked' às 14:00", status == "booked" and starts_at == at(14))
    check("o novo manteve o nome e o serviço", (name, service) == (PATIENT, "consulta"))


async def scenario_touching(conn: psycopg.AsyncConnection) -> None:
    old_id = await book(conn, at(13))
    new_id = await reschedule(conn, old_id, at(13, 30))

    _, _, starts_at, status = await fetch(conn, new_id)
    check("o novo está 'booked' às 13:30", status == "booked" and starts_at == at(13, 30))

    # O antigo foi cancelado ANTES do novo entrar, então quem garantiu o passo
    # acima foi a ordem do caso de uso, não o '[)'. Para ver o '[)' do banco
    # trabalhando, é preciso dois 'booked' encostados: outro paciente pega as
    # 13:00, que ficaram livres. 13:00–13:30 e 13:30–14:00 se tocam, mas não se
    # sobrepõem. Com '[]', o banco recusaria (23P01 -> SlotUnavailable).
    other_id = await book(conn, at(13), name=OTHER_PATIENT, phone=OTHER_PHONE)
    check(
        "outro paciente agenda às 13:00, encostado no novo (o '[)' do banco)",
        await status_of(conn, other_id) == "booked",
    )


async def scenario_slot_taken(conn: psycopg.AsyncConnection) -> None:
    await book(conn, at(15), name=OTHER_PATIENT, phone=OTHER_PHONE)  # alguém já tem as 15:00
    old_id = await book(conn, at(13))

    try:
        await reschedule(conn, old_id, at(15))
        check("recusou o horário ocupado", False)
    except SlotUnavailable as error:
        check(f"recusou -> SlotUnavailable: {error}", True)

    # O cancelamento aconteceu ANTES da falha. A transação do caso de uso tem
    # que tê-lo desfeito: o paciente não pode ficar sem horário nenhum. É o
    # motivo do ADR #5.
    check("o antigo continua 'booked'", await status_of(conn, old_id) == "booked")
    # Exatamente 1: nem 0 (perdeu o horário), nem 2 (ganhou um a mais).
    check("o paciente tem exatamente 1 agendamento 'booked'", await count_booked(conn, PHONE) == 1)


async def scenario_wrong_phone(conn: psycopg.AsyncConnection) -> None:
    old_id = await book(conn, at(13))

    try:
        await reschedule(conn, old_id, at(14), phone=OTHER_PHONE)
        check("recusou o telefone errado", False)
    except AppointmentNotFound as error:
        check(f"recusou -> AppointmentNotFound: {error}", True)

    check("o antigo continua 'booked'", await status_of(conn, old_id) == "booked")
    check("nada foi marcado às 14:00", await count_booked(conn) == 1)


async def scenario_overlaps_itself(conn: psycopg.AsyncConnection) -> None:
    old_id = await book(conn, at(15), service_name="avaliação")  # 15:00–15:40

    # Contraprova: com o antigo ainda 'booked', 15:30 é recusado, porque
    # 15:30–16:10 se sobrepõe a 15:00–15:40. É exatamente o que aconteceria se
    # o caso de uso agendasse ANTES de cancelar.
    label = "contraprova: agendar 15:30 com o antigo ainda 'booked' é recusado"
    try:
        await book(conn, at(15, 30), service_name="avaliação")
        check(label, False)
    except SlotUnavailable:
        check(label, True)

    new_id = await reschedule(conn, old_id, at(15, 30))

    check("o antigo ficou 'canceled'", await status_of(conn, old_id) == "canceled")
    _, service, starts_at, status = await fetch(conn, new_id)
    check(
        "o novo está 'booked' às 15:30, ainda avaliação",
        status == "booked" and starts_at == at(15, 30) and service == "avaliação",
    )


SCENARIOS = [
    ("caminho feliz: consulta das 13:00 para as 14:00", scenario_happy_path),
    ("horários encostados: consulta das 13:00 para as 13:30", scenario_touching),
    ("horário novo ocupado: consulta das 13:00 para as 15:00, que já é de outro", scenario_slot_taken),
    ("telefone errado: tentar remarcar com o número de outra pessoa", scenario_wrong_phone),
    ("sobreposição com o próprio horário: avaliação das 15:00 para as 15:30", scenario_overlaps_itself),
]


async def main() -> None:
    # autocommit=True, como no check_book: assim o conn.transaction() abaixo
    # é uma transação de verdade, e o do caso de uso vira SAVEPOINT dentro dela.
    async with await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True) as conn:
        # Pré-condição: o dia tem que começar vazio, senão um agendamento que
        # já estava lá mudaria o resultado dos cenários.
        if await count_booked(conn) > 0:
            print("Já existem agendamentos 'booked' em 07/01/2099. Escolha outro DAY. Abortando.")
            raise SystemExit(1)

        for number, (title, scenario) in enumerate(SCENARIOS, start=1):
            print(f"\n{number}. {title}:")
            async with conn.transaction(force_rollback=True):
                try:
                    await scenario(conn)
                except Exception as error:
                    # Um erro que nenhum cenário esperava vira ❌, e o script
                    # segue para os próximos cenários em vez de parar no meio.
                    check(f"erro inesperado -> {type(error).__name__}: {error}", False)

        # Prova de que o force_rollback funcionou: nada do que os cenários
        # criaram (nem 'booked', nem 'canceled') ficou na tabela.
        cur = await conn.execute(
            "select count(*) from appointments where patient_phone = any(%s)",
            ([PHONE, OTHER_PHONE],),
        )
        leftovers = (await cur.fetchone())[0]
        print("\nlimpeza:")
        check("nada ficou gravado no banco (force_rollback)", leftovers == 0)

    if failures:
        print(f"\n{len(failures)} conferência(s) falharam.")
        raise SystemExit(1)
    print("\nTudo certo: os 5 cenários passaram.")


asyncio.run(main())
