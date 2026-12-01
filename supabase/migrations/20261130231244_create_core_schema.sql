create table services (
    id              uuid    primary key default gen_random_uuid(),
    name            text    not null    unique,
    duration_min    int     not null    check (duration_min > 0),
    price_cents     int     not null    check (price_cents >= 0),
    active          boolean not null    default true,
    created_at      timestamptz not null default now()
);

create table appointments (
    id              uuid    primary key default gen_random_uuid(),
    patient_name    text    not null,
    patient_phone   text    not null,
    service_id      uuid    not null references services (id) on delete restrict,
    starts_at       timestamptz not null,
    ends_at         timestamptz not null,
    status          text not null default 'booked' check (status in ('booked', 'canceled')),
    created_at      timestamptz not null default now(),

    check (ends_at > starts_at)
);

create table conversations (
    id              uuid    primary key default gen_random_uuid(),
    started_at      timestamptz not null default now(),
    ended_at        timestamptz,
    duration_s      int     check (duration_s >= 0),
    cost_cents      int     check (cost_cents >= 0),
    room_name       text    not null,
    metrics         jsonb
);

create table messages(
    id              uuid    primary key default gen_random_uuid(),
    conversation_id uuid    not null    references conversations (id) on delete cascade,
    role            text not null check (role in ('user', 'assistant', 'tool')),
    content         text not null,
    created_at      timestamptz not null default now()
);

create index messages_conversation_id_idx on messages (conversation_id);


alter table services      enable row level security;
alter table appointments  enable row level security;
alter table conversations enable row level security;
alter table messages      enable row level security;