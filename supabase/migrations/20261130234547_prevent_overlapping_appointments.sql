alter table appointments
    add constraint appointments_no_overlap
    exclude using gist (
        tstzrange(starts_at, ends_at, '[)') with &&
    )
    where (status = 'booked');