from datetime import datetime, date, time, timedelta, tzinfo
from uuid import UUID

import psycopg

from ..db.appointments import (
    fetch_booked_intervals,
    fetch_upcoming_appointment,
    fetch_upcoming_appointments_by_phone,
    insert_appointment,
    set_appointment_canceled,
)
from ..db.services import fetch_service_by_name
from ..domain.availability import find_available_slots
from ..domain.business_hours import BUSINESS_HOURS
from ..domain.errors import AppointmentNotFound, ServiceNotFound, SlotUnavailable
from ..domain.phone import normalize_phone


async def list_available_slots(
        conn: psycopg.AsyncConnection,
        service_name: str,
        day: date,
        now: datetime,
        tz: tzinfo,
) -> list[datetime]:
    service = await fetch_service_by_name(conn=conn, service=service_name)

    if service is None:
        raise ServiceNotFound(f"serviço '{service_name}' não encontrado")

    start = datetime.combine(day, time(), tzinfo=tz)
    end = start + timedelta(days=1)

    booked = await fetch_booked_intervals(conn=conn, day_start=start, day_end=end)
    business_hours = BUSINESS_HOURS[day.weekday()]
    available_slots = find_available_slots(
        day=day,
        business_hours=business_hours,
        booked=booked,
        duration=timedelta(minutes=service[2]),
        now=now, tz=tz
    )

    return available_slots


async def book_appointment(
        conn: psycopg.AsyncConnection,
        service_name: str,
        starts_at: datetime,
        patient_name: str,
        patient_phone: str,
        now: datetime,
        tz: tzinfo
) -> UUID:

    phone = normalize_phone(patient_phone)
    service = await fetch_service_by_name(conn, service_name)

    if service is None:
        raise ServiceNotFound(f"serviço '{service_name}' não encontrado")

    local_start = starts_at.astimezone(tz)  # o horário como o paciente pensa nele
    day = local_start.date()
    ends_at: datetime = starts_at + timedelta(minutes=service[2])

    available_slots = await list_available_slots(conn, service_name, day, now, tz)

    if starts_at not in available_slots:
        raise SlotUnavailable(
            f"horário {local_start:%d/%m às %H:%M} indisponível para {service_name}"
        )

    try:
        async with conn.transaction():
            appointment_id = await insert_appointment(
                conn=conn,
                patient_name=patient_name,
                patient_phone=phone,
                service_id=service[0],
                starts_at=starts_at,
                ends_at=ends_at,
            )
    except psycopg.errors.ExclusionViolation as error:
        raise SlotUnavailable("Esse horário estava livre há um instante, mas alguém pegou agora") from error

    return appointment_id


async def find_appointments(
    conn: psycopg.AsyncConnection,
    patient_phone: str,
    now: datetime
) -> list[tuple[UUID, str, datetime]]:

    phone = normalize_phone(patient_phone)
    appointments = await fetch_upcoming_appointments_by_phone(conn, phone, now)

    return appointments


async def cancel_appointment(
    conn: psycopg.AsyncConnection,
    starts_at: datetime,
    patient_phone: str,
    now: datetime,
) -> None:

    phone = normalize_phone(patient_phone)

    async with conn.transaction():
        appointment_canceled = await set_appointment_canceled(
            conn, starts_at=starts_at, phone=phone, now=now
        )

    if appointment_canceled is None:
        raise AppointmentNotFound("Nenhum agendamento encontrado")


async def reschedule_appointment(
    conn: psycopg.AsyncConnection,
    starts_at: datetime,
    patient_phone: str,
    new_starts_at: datetime,
    now: datetime,
    tz: tzinfo,
) -> UUID:

    phone = normalize_phone(patient_phone)

    async with conn.transaction():
        old_appointment = await fetch_upcoming_appointment(
            conn, starts_at=starts_at, phone=phone, now=now
        )
        if old_appointment is None:
            raise AppointmentNotFound("Nenhum agendamento encontrado")
        patient_name, service_name = old_appointment
        # Cancela ANTES de agendar: o horário antigo ainda "booked" bloquearia um
        # novo que se sobrepõe a ele (ex.: avaliação de 40 min, 15:00 -> 15:30).
        # Se o agendamento falhar, a transação desfaz o cancelamento também.
        await cancel_appointment(conn, starts_at=starts_at, patient_phone=phone, now=now)
        new_appointment_id = await book_appointment(conn, service_name, new_starts_at, patient_name, phone, now, tz)

    return new_appointment_id
