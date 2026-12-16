create extension if not exists pg_cron with schema pg_catalog;

grant usage on schema cron to postgres;
grant all privileges on all tables in schema cron to postgres;

create or replace function public.delete_expired_conversations()
returns integer
language sql
set search_path = ''
as $$
    with apagadas as (
        delete from public.conversations
        where started_at < now() - interval '90 days'
        returning 1
    )
    select count(*)::integer from apagadas;
$$;

revoke execute on function public.delete_expired_conversations()
    from public, anon, authenticated, service_role;

comment on function public.delete_expired_conversations() is
    'Apaga as conversas com mais de 90 dias, por started_at; as mensagens vão junto, por CASCADE, e os agendamentos não são afetados. Devolve quantas conversas apagou. Roda todo dia às 03:00 de Brasília (06:00 UTC: o pg_cron usa UTC) no job "delete-expired-conversations". Ver a ADR #13 em docs/SYSTEM_DESIGN.md.';

select cron.schedule(
    'delete-expired-conversations',
    '0 6 * * *',
    $$ select public.delete_expired_conversations() $$
);
