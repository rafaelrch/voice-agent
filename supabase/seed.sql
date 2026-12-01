insert into services (name, duration_min, price_cents)
values
    ('consulta', 30, 25000),
    ('retorno', 20, 0),
    ('avaliação', 40, 15000)
on conflict (name) do nothing;