from datetime import datetime, date, time, timedelta, tzinfo
from uuid import UUID
import psycopg
from ..db.services import fetch_service_by_name
from ..db.appointments import fetch_booked_intervals, insert_appointment, fetch_upcoming_appointments_by_phone, set_appointment_canceled
from ..domain.availability import find_available_slots
from ..domain.business_hours import BUSINESS_HOURS
from ..domain.phone import normalize_phone
from ..domain.errors import ServiceNotFound, SlotUnavailable, AppointmentNotFound



async def list_available_slots(
        conn: psycopg.AsyncConnection, 
        service_name: str, 
        day: date,
        now: datetime,
        tz: tzinfo,
) -> list[datetime]:
    service = await fetch_service_by_name(conn=conn, service=service_name)

    if service is None:
        raise ValueError(f"This service not found: {service_name}")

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

    if service == None:
        raise ServiceNotFound("Serviço não encontrado")

    day = starts_at.astimezone(tz).date()
    ends_at: datetime = starts_at + timedelta(minutes=service[2])

    available_slots = await list_available_slots(conn, service_name, day, now, tz)

    if starts_at not in available_slots:
        raise SlotUnavailable("Horário indisponível")

    try:
        async with conn.transaction():
            appointment_id = await insert_appointment(conn, patient_name, phone, service[0], starts_at, ends_at)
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
    appointment_id: UUID,
    patient_phone: str,
    now: datetime,
) -> None:

    phone = normalize_phone(patient_phone)

    async with conn.transaction():
        appointment_canceled = await set_appointment_canceled(conn, appointment_id, phone, now)

    if appointment_canceled is None:
        raise AppointmentNotFound("Nenhum agentamento encontrado")

    return None
