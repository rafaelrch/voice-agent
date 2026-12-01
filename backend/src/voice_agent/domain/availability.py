from datetime import datetime, date, time, timedelta, tzinfo


def find_available_slots(
        day: date,
        business_hours: list[tuple[time, time]],
        booked: list[tuple[datetime, datetime]],
        duration: timedelta,
        now: time,
        tz: tzinfo,
        step: timedelta = timedelta(minutes=30)
) -> list[datetime]:

    if now.tzinfo is None:
        raise ValueError("Tz tem que ter um fuso")

    if duration <= timedelta(0):
        raise ValueError("A duração tem que ser maior que 0")

    if step <= timedelta(0):
        raise ValueError("Step tem que ser maior que 0")

    slots: list[datetime] = []

    for opens, closed in business_hours:
        block_start = datetime.combine(day, opens, tz)
        block_end = datetime.combine(day, closed, tz)

        candidate = block_start

        while candidate + duration <= block_end:
            candidate_end = candidate + duration
            starts_in_future = candidate > now

            is_free = not any(
                _overlaps(candidate, candidate_end, busy_start, busy_end)
                for busy_start, busy_end in booked
            )

            if starts_in_future and is_free:
                slots.append(candidate)

            candidate += step

    return sorted(slots)

def _overlaps(start_a: datetime, end_a: datetime, start_b: datetime, end_b: datetime) -> bool:
    return start_a < end_b and start_b < end_a
