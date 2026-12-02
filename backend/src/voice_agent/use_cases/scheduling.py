from datetime import datetime, date, time, timedelta, tzinfo
import psycopg
from ..db.services import fetch_service_by_name
from ..db.appointments import fetch_booked_intervals
from ..domain.availability import find_available_slots
from ..domain.business_hours import BUSINESS_HOURS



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

    
