from datetime import datetime
import psycopg
from uuid import UUID

async def fetch_booked_intervals(
    conn: psycopg.AsyncConnection, day_start: datetime, day_end: datetime
) -> list[tuple[datetime, datetime]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            select starts_at, ends_at
                from appointments
                where status = 'booked' and starts_at >= %s and starts_at < %s
                order by starts_at ASC;
            """,
            (day_start, day_end),
        )
        return await cur.fetchall()

async def insert_appointment(
        conn: psycopg.AsyncConnection,
        patient_name: str,
        patient_phone: str,
        service_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
) -> UUID:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO appointments (patient_name, patient_phone, service_id, starts_at, ends_at)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id;
            """,
            (patient_name, patient_phone, service_id, starts_at, ends_at),
        )
        result = await cur.fetchone()
        return result[0]

async def fetch_upcoming_appointments_by_phone(
    conn: psycopg.AsyncConnection,
    phone: str,
    now: datetime,
) -> list[tuple[UUID, str, datetime]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            select appointments.id, services.name, appointments.starts_at
                from appointments
                inner join services
                on appointments.service_id = services.id
                where appointments.patient_phone = %s and appointments.status = 'booked' and appointments.starts_at > %s
                order by appointments.starts_at asc;
            """,
            (phone, now),
        )
        return await cur.fetchall()

async def set_appointment_canceled(
    conn: psycopg.AsyncConnection,
    starts_at: datetime,
    phone: str,
    now: datetime,
) -> UUID | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            update appointments
                set status = 'canceled'
                where patient_phone = %s and starts_at = %s and status = 'booked' and starts_at > %s
                returning id;
            """,
            (phone, starts_at, now),
        )
        result = await cur.fetchone()

        if result is None:
            return None

        return result[0]


async def fetch_upcoming_appointment(
    conn: psycopg.AsyncConnection,
    starts_at: datetime,
    phone: str,
    now: datetime,
) -> tuple[str, str] | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            select appointments.patient_name, services.name
                from appointments
                inner join services
                on appointments.service_id = services.id
                where appointments.patient_phone = %s and appointments.starts_at = %s and appointments.status = 'booked' and appointments.starts_at > %s;
            """,
            (phone, starts_at, now),
        )

        return await cur.fetchone()


async def fetch_appointments_between(
    conn: psycopg.AsyncConnection,
    start: datetime,
    end: datetime,
) -> list[tuple[UUID, str, str, str, datetime, datetime, str]]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            select appointments.id, appointments.patient_name, appointments.patient_phone,
                   services.name, appointments.starts_at, appointments.ends_at, appointments.status
                from appointments
                inner join services
                on appointments.service_id = services.id
                where appointments.starts_at >= %s and appointments.starts_at < %s
                order by appointments.starts_at asc;
            """,
            (start, end),
        )
        return await cur.fetchall()
